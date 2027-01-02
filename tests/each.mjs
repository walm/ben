// Run node --test tests/each.mjs after building ./ben.
import assert from "node:assert/strict";
import { execFile, execFileSync } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));

async function fixture(t, respond) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "ben-each-")));
  const cwd = join(root, "project");
  mkdirSync(cwd);
  const env = {
    PATH: process.env.PATH, HOME: root, BEN_HOME: join(root, ".ben"), BEN_API_KEY: "local-key",
  };
  let failure;
  const server = createServer(async (req, res) => {
    try {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const body = JSON.parse(Buffer.concat(chunks).toString());
      const message = await respond(body, res);
      if (message === undefined) return;
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({
        choices: [{ finish_reason: message.tool_calls ? "tool_calls" : "stop", message }],
        usage: { prompt_tokens: 7, completion_tokens: 2 },
      }));
    } catch (error) {
      failure ??= error;
      res.writeHead(400).end("{}");
    }
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => {
    server.closeAllConnections();
    server.close();
    rmSync(root, { recursive: true, force: true });
    if (failure) throw failure;
  });
  const base = "http://127.0.0.1:" + server.address().port + "/v1";
  function each(args, stdin) {
    const pending = promisify(execFile)(binary, ["--api-base", base, "each", ...args],
      { cwd, env, timeout: 12_000 });
    pending.child.stdin.end(stdin);
    return pending;
  }
  return { cwd, env, each };
}

const answer = content => ({ role: "assistant", content });
const tools = body => body.tools.map(tool => tool.function.name).sort();
const rows = text => text.trimEnd().split("\n").map(line => JSON.parse(line));

test("each starts workers directly, fills up to two slots and reports failures in input order", async t => {
  const third = Promise.withResolvers();
  let active = 0, calls = 0;
  const { each, env } = await fixture(t, async (body, res) => {
    assert.deepEqual(tools(body), ["list", "read", "search", "web_fetch"]);
    const user = body.messages.filter(m => m.role === "user");
    assert.equal(user.length, 1);
    const item = JSON.parse(user[0].content.match(/^Assignment\nInspect (".*")$/)[1]);
    calls++;
    assert.ok(++active <= 2);
    if (item === "slow") {
      const timeout = setTimeout(() => third.reject(new Error("worker slots were not reused")), 4000);
      try { await third.promise; } finally { clearTimeout(timeout); }
    }
    active--;
    if (item === "fail") {
      res.writeHead(400).end('{"error":{"message":"bad item"}}');
      return;
    }
    if (item === "last") third.resolve();
    return answer("checked " + item);
  });
  const result = await each(["-j", "2", "--json", "--yes", "--code-mode", "Inspect {}"],
    "slow\r\n\nfail\nlast").catch(e => e);
  assert.equal(result.code, 1);
  assert.equal(calls, 3);
  assert.match(result.stderr, /ben each · \[2\/3\] failed/);
  const data = rows(result.stdout);
  assert.deepEqual(data.map(r => [r.index, r.item, r.ok, r.answer]), [
    [1, "slow", true, "checked slow"],
    [2, "fail", false, ""],
    [3, "last", true, "checked last"],
  ]);
  assert.match(data[1].error, /400|bad item/);
  assert.equal(data[0].usage.input, 7);
  assert.equal(data[2].usage.turns, 1);
  assert.ok(!existsSync(join(env.BEN_HOME, "sessions")));
});

test("NUL-delimited input is quoted as data and terminal controls are filtered", async t => {
  const item = " $HOME '\n\"{}";
  const { each } = await fixture(t, body => {
    assert.equal(body.messages.at(-1).content, "Assignment\nInspect\nItem: " + JSON.stringify(item));
    return answer("done\x1b[2J");
  });
  const result = await each(["--jobs", "1", "Inspect", "-0"], item + "\0");
  assert.equal(result.stdout, "[1/1] " + JSON.stringify(item) + "\ndone�[2J\n");
});

test("each refuses invalid batches before starting workers", async t => {
  const { each } = await fixture(t, () => assert.fail("unexpected model request"));
  for (const [args, input, pattern] of [
    [["inspect"], "\n", /Pipe one/],
    [["inspect"], "a\n".repeat(129), /128 items/],
    [["--worker-writes", "inspect"], "a\n".repeat(17), /16 items/],
    [["-j", "5", "inspect"], "a", /1 to 4/],
    [["--max-cost", "1", "inspect"], "a", /--max-cost/],
    [["--worker-writes", "--read-only", "inspect"], "a", /read-only/],
    [["inspect"], "a\0b", /-0/],
  ]) {
    await assert.rejects(each(args, input), e => e.code === 1 && e.stdout === "" && pattern.test(e.stderr));
  }
});

test("each --worker-writes changes only separate worktrees at HEAD", async t => {
  const { each, cwd, env } = await fixture(t, body => {
    assert.deepEqual(tools(body), ["edit", "list", "read", "search", "web_fetch", "write"]);
    const last = body.messages.at(-1);
    if (last.role === "tool") {
      assert.match(last.content, /Wrote/);
      return answer("edited");
    }
    const content = JSON.parse(last.content.split("Edit ")[1]);
    const args = { path: "tracked", oldText: "initial", newText: content };
    return { role: "assistant", content: null, tool_calls: [
      { id: "edit", type: "function", function: { name: "edit", arguments: JSON.stringify(args) } },
    ] };
  });
  const git = (...args) => execFileSync("git", args, { cwd, env });
  git("init", "--quiet");
  writeFileSync(join(cwd, "tracked"), "initial");
  git("add", "tracked");
  git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test");
  writeFileSync(join(cwd, "tracked"), "uncommitted");
  const { stdout } = await each(["--worker-writes", "--json", "Edit {}"], "one\ntwo\n");
  const data = rows(stdout);
  assert.equal(data.length, 2);
  assert.notEqual(data[0].worktree, data[1].worktree);
  for (const row of data) {
    assert.equal(row.answer, "edited");
    assert.equal(row.usage.turns, 2);
    assert.equal(readFileSync(join(row.worktree, "tracked"), "utf8"), row.item);
  }
  assert.equal(readFileSync(join(cwd, "tracked"), "utf8"), "uncommitted");
});

test("interrupting each closes the request and does not start the next item", async t => {
  let calls = 0;
  const closed = Promise.withResolvers();
  const { each } = await fixture(t, (_body, res) => {
    calls++;
    res.on("close", closed.resolve);
    pending.child.kill("SIGINT");
  });
  const pending = each(["-j", "1", "Inspect {}"], "one\ntwo\n");
  await assert.rejects(pending, e => e.signal === "SIGINT");
  const timeout = setTimeout(() => closed.reject(new Error("request left open")), 3000);
  try { await closed.promise; } finally { clearTimeout(timeout); }
  assert.equal(calls, 1);
});
