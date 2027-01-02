// Run node --test tests/isolation.mjs after building ./ben.
import assert from "node:assert/strict";
import { execFile, execFileSync, spawnSync } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));

function fixture(t) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "ben-isolation-")));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "project with spaces");
  const env = {
    PATH: process.env.PATH, HOME: root, BEN_HOME: join(root, ".ben"),
    BEN_API_KEY: "test-key", NO_COLOR: "1",
  };
  mkdirSync(cwd);
  function run(args, input = "") {
    return spawnSync(binary, args, { cwd, env, input, timeout: 10_000, encoding: "utf8" });
  }
  function git(...args) {
    return execFileSync("git", args, { cwd, env, encoding: "utf8" });
  }
  function init() {
    git("init", "--quiet");
    writeFileSync(join(cwd, "tracked"), "committed");
    git("add", "tracked");
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test");
  }
  return { root, cwd, run, git, init, env };
}

test("remembered trust checks the current directory identity and respects --no-config", t => {
  const { root, cwd, run } = fixture(t);
  const marker = "project-specific-phrase";
  writeFileSync(join(cwd, "AGENTS.md"), marker);
  assert.equal(run(["trust"]).status, 0);
  assert.ok(run(["prompt"]).stdout.includes(marker));
  assert.ok(!run(["--no-config", "prompt"]).stdout.includes(marker));
  renameSync(cwd, join(root, "moved"));
  mkdirSync(cwd);
  writeFileSync(join(cwd, "AGENTS.md"), marker);
  assert.ok(!run(["prompt"]).stdout.includes(marker));
  assert.equal(run(["trust"]).status, 0);
  assert.equal(run(["untrust"]).status, 0);
  assert.ok(!run(["prompt"]).stdout.includes(marker));
});

test("auto mode never grants piped chat commands full privileges", t => {
  const { cwd, run, env } = fixture(t);
  const input = "!echo shell > blocked\n/sandbox off\n/tools enable subagent --save\n/mcp remove demo\n/q\n";
  const result = run(["--mode", "auto"], input);
  assert.equal(result.status, 0);
  assert.equal((result.stderr.match(/require --yes/g) || []).length, 4);
  assert.ok(!existsSync(join(cwd, "blocked")));
  assert.ok(!existsSync(join(env.BEN_HOME, "settings.json")));
});

test("hook gets exact Bash command on stdin and can veto even automatic approval", t => {
  const { root, cwd, run } = fixture(t);
  const hook = join(root, "command check");
  writeFileSync(hook, '#!/bin/sh\ncat > inspected\ntest -z "$BEN_API_KEY" && grep -q allowed inspected\n', { mode: 0o700 });
  const denied = "printf refused > blocked";
  let result = run(["--yes", "--pre-bash-hook", hook], "!" + denied + "\n/q\n");
  assert.match(result.stderr, /denied by pre-execution hook/);
  assert.equal(readFileSync(join(cwd, "inspected"), "utf8"), denied);
  assert.ok(!existsSync(join(cwd, "blocked")));
  result = run(["--yes", "--pre-bash-hook", hook], "!printf allowed\n/q\n");
  assert.equal(result.stdout.trim(), "allowed");
  result = run(["--yes", "--pre-bash-hook", join(root, "missing")], "!printf allowed\n/q\n");
  assert.match(result.stderr, /denied by pre-execution hook/);
  assert.equal(result.stdout, "");
});

test("OS write sandbox allows edits in the workspace and blocks sibling writes", t => {
  if (process.platform !== "darwin" && !existsSync("/usr/bin/bwrap")) {
    return t.skip("Requires sandbox-exec or bubblewrap");
  }
  const { root, cwd, run } = fixture(t);
  const result = run(["--yes", "--sandbox"], "!printf ok > inside\n!printf blocked > ../outside\n/q\n");
  assert.ok(!existsSync(join(root, "outside")), "sandbox permitted an outside write");
  assert.ok(existsSync(join(cwd, "inside")), result.stderr);
  assert.equal(readFileSync(join(cwd, "inside"), "utf8"), "ok");
});

test("worktree runs at HEAD and retains edits independently of the original checkout", t => {
  const { cwd, init, git, run } = fixture(t);
  init();
  writeFileSync(join(cwd, "tracked"), "dirty");
  const result = run(["--yes", "--worktree"], "!cat tracked\n!printf edited > tracked\n/q\n");
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout.trim(), "committed");
  const path = result.stderr.match(/Git worktree · (.+)/)[1];
  assert.ok(git("worktree", "list", "--porcelain").includes("worktree " + path));
  assert.equal(readFileSync(join(path, "tracked"), "utf8"), "edited");
  assert.equal(readFileSync(join(cwd, "tracked"), "utf8"), "dirty");
});

test("worker write access is opt-in and does not apply to nested researchers", async t => {
  const { cwd, init, run, env } = fixture(t);
  init();
  assert.ok(run(["--worker-writes", "--read-only", "tools"]).status > 0);
  assert.ok(run(["--worker-depth", "4", "tools"]).status > 0);
  assert.ok(run(["--parallelism", "0", "tools"]).status > 0);

  const prompts = [];
  function call(name, args) {
    return { role: "assistant", content: null, tool_calls: [
      { id: "call-" + name, type: "function", function: { name, arguments: JSON.stringify(args) } }
    ] };
  }
  const replies = [
    call("subagent", { task: "Edit the tracked file" }),
    call("write", { path: "tracked", content: "private" }),
    call("subagent", { task: "Check changes" }),
    { role: "assistant", content: "checked" },
    { role: "assistant", content: "edited" },
    { role: "assistant", content: "done" },
  ];
  const server = createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    prompts.push(JSON.parse(Buffer.concat(chunks).toString()));
    const message = replies.shift();
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({
      choices: [{ finish_reason: message?.tool_calls ? "tool_calls" : "stop", message }],
      usage: { prompt_tokens: 10, completion_tokens: 2 },
    }));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port + "/v1";
  const { stdout } = await promisify(execFile)(binary, ["--api-base", base, "--worker-writes",
    "--worker-depth", "2", "-p", "coordinate"], { cwd, env, timeout: 15_000 });
  assert.equal(stdout.trim(), "done");
  const names = i => prompts[i].tools.map(x => x.function.name).sort();
  assert.deepEqual(names(1), ["edit", "list", "read", "search", "subagent", "web_fetch", "write"]);
  assert.deepEqual(names(3), ["list", "read", "search", "web_fetch"]);
  const path = prompts.at(-1).messages.at(-1).content.match(/Git worktree · (.+)/)[1];
  assert.equal(readFileSync(join(path, "tracked"), "utf8"), "private");
  assert.equal(readFileSync(join(cwd, "tracked"), "utf8"), "committed");
  assert.match(run(["stats"]).stdout, /6 model calls · 60 in · 12 out/);
});

test("interrupting a supervised turn closes an in-flight worker request", async t => {
  const { cwd, env } = fixture(t);
  let requests = 0;
  let disconnected = false;
  const server = createServer(async (req, res) => {
    for await (const _ of req) {} // Drain the request before simulating a stalled model.
    if (++requests === 1) {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ choices: [{ finish_reason: "tool_calls", message: { role: "assistant", content: null,
        tool_calls: [{ id: "worker", type: "function", function: { name: "subagent", arguments: '{"task":"inspect"}' } }]
      } }] }));
    } else {
      res.on("close", () => { disconnected = true; });
      pending.child.stdin.end(); // EOF is the supervisor's cancellation signal.
    }
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => { server.closeAllConnections(); server.close(); });
  const base = "http://127.0.0.1:" + server.address().port + "/v1";
  const frame = JSON.stringify({ options: { base, workers: true, model: "fixture", stream: false, ephemeral: true },
    session: {}, text: "coordinate" });
  const pending = promisify(execFile)(binary, ["--turn-pipe"], { cwd, env, timeout: 5000 });
  pending.child.stdin.write(Buffer.byteLength(frame) + "\n" + frame);
  const { stdout } = await pending;
  const final = JSON.parse(stdout.trim().split("\n").at(-1));
  assert.equal(final.type, "finish");
  assert.match(JSON.parse(final.content).outcome.content, /interrupt/i);
  assert.equal(requests, 2);
  assert.equal(disconnected, true, "worker left its provider request open");
});
