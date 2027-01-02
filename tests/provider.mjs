// Run with node --test tests/provider.mjs after building ./ben.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));
const run = promisify(execFile);

// Each request consumes one expected turn. Forward assertions in the server
// back to the test so a wire mismatch reports the original assertion.
async function fixture(t, turns, provider = "openai") {
  const root = mkdtempSync(join(tmpdir(), "ben-test-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "project");
  mkdirSync(cwd);
  const env = {
    PATH: process.env.PATH, HOME: root, BEN_HOME: join(root, ".ben"),
    BEN_API_KEY: "local-key", NO_COLOR: "1",
  };
  let failure;
  const server = createServer(async (req, res) => {
    try {
      assert.equal(req.method, "POST");
      if (provider === "anthropic") {
        assert.equal(req.url, "/v1/messages");
        assert.equal(req.headers["x-api-key"], env.BEN_API_KEY);
        assert.equal(req.headers["anthropic-version"], "2023-06-01");
      } else {
        assert.equal(req.url, "/v1/chat/completions");
        assert.equal(req.headers.authorization, "Bearer " + env.BEN_API_KEY);
      }
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const body = JSON.parse(Buffer.concat(chunks).toString());
      const respond = turns.shift();
      assert.ok(respond, "unexpected model turn");
      const reply = await respond(body);
      if (Array.isArray(reply)) {
        res.writeHead(200, { "content-type": "text/event-stream" });
        for (const data of reply) {
          const line = Buffer.from("data: " + (typeof data === "string" ? data : JSON.stringify(data)) + "\r\n\r\n");
          const cut = Math.max(1, line.indexOf("🐝") + 1);
          res.write(line.subarray(0, cut));
          await new Promise(resolve => setTimeout(resolve, 3));
          res.write(line.subarray(cut));
        }
        res.end();
      } else {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify(reply));
      }
    } catch (error) {
      failure ??= error;
      res.writeHead(400).end("{}");
    }
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port + "/v1";
  async function ben(args, stdin = "") {
    const result = run(binary, ["--api-base", base, "--provider", provider, ...args],
      { cwd, env, timeout: 20_000 });
    result.child.stdin.end(stdin);
    try {
      return (await result).stdout.trim();
    } finally {
      if (failure) throw failure;
    }
  }
  return { cwd, ben, done: () => assert.equal(turns.length, 0, "missing model turns") };
}

function answer(content) {
  return { choices: [{ finish_reason: "stop", message: { role: "assistant", content } }] };
}

function call(name, args) {
  const tool = { id: "call-" + name, type: "function", function: { name, arguments: JSON.stringify(args) } };
  return { choices: [{
    finish_reason: "tool_calls", message: { role: "assistant", content: null, tool_calls: [tool] },
  }] };
}

function result(body, name) {
  const message = body.messages.at(-1);
  assert.equal(message.role, "tool");
  assert.equal(message.tool_call_id, "call-" + name);
  return message.content;
}

const toolNames = body => body.tools.map(tool => tool.function.name);

test("stdin, approved write, JSON events and continuation across processes", async t => {
  const text = 'Hello "Ben"\n🐝\n';
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.equal(body.messages.at(-1).content.trim(), "Write the file");
      assert.ok(toolNames(body).includes("write"));
      return call("write", { path: "note.txt", content: text });
    },
    body => {
      assert.match(result(body, "write"), /note\.txt/);
      assert.equal(readFileSync(join(cwd, "note.txt"), "utf8"), text);
      return answer("Saved");
    },
    body => {
      assert.equal(body.messages.at(-1).content, "What happened?");
      assert.equal(body.messages.at(-2).content, "Saved");
      assert.equal(body.messages.at(-3).tool_call_id, "call-write");
      return answer("I saved the note.");
    },
  ]);
  const output = await ben(["-p", "-", "--files", "--yes", "--json"], "Write the file\n");
  const events = output.split("\n").map(line => JSON.parse(line));
  assert.ok(events.some(event => event.type === "tool" && event.name === "write"));
  assert.equal(events.at(-1).type, "answer");
  assert.equal(events.at(-1).content, "Saved");
  assert.equal(await ben(["-c", "-p", "What happened?"]), "I saved the note.");
  done();
});

test("a non-interactive write requires explicit approval", async t => {
  const { cwd, ben, done } = await fixture(t, [
    () => call("write", { path: "blocked", content: "should never exist" }),
    body => {
      assert.match(result(body, "write"), /denied/i);
      return answer("Skipped");
    },
  ]);
  assert.equal(await ben(["--files", "-p", "Write"]), "Skipped");
  assert.ok(!existsSync(join(cwd, "blocked")));
  done();
});

test("auto mode gives the model guarded file edits and denies non-interactive Bash", async t => {
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.ok(toolNames(body).includes("write"));
      return call("write", { path: "note", content: "updated" });
    },
    body => {
      assert.match(result(body, "write"), /note/);
      return call("write", { path: ".env", content: "blocked" });
    },
    body => {
      assert.match(result(body, "write"), /protected/);
      return call("bash", { command: "echo ran > blocked" });
    },
    body => {
      assert.match(result(body, "bash"), /denied/i);
      return answer("Done");
    },
  ]);
  assert.equal(await ben(["--mode", "auto", "-p", "Try tools"], "yes\n"), "Done");
  assert.equal(readFileSync(join(cwd, "note"), "utf8"), "updated");
  assert.ok(!existsSync(join(cwd, ".env")));
  assert.ok(!existsSync(join(cwd, "blocked")));
  done();
});

test("read-only blocks unadvertised shell calls even with automatic approval", async t => {
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.ok(!toolNames(body).includes("bash"));
      return call("bash", { command: "echo ran > blocked" });
    },
    body => {
      assert.match(result(body, "bash"), /denied|disabled/i);
      return answer("Blocked");
    },
  ]);
  await ben(["--read-only", "--yes", "-p", "Inspect"]);
  assert.ok(!existsSync(join(cwd, "blocked")));
  done();
});

test("the default shell runs without the provider key", async t => {
  const { ben, done } = await fixture(t, [
    body => {
      assert.deepEqual(toolNames(body).sort(), ["bash", "codemode", "edit", "list", "read", "search", "web_fetch", "write"]);
      return call("bash", { command: 'if [ -z "$BEN_API_KEY" ]; then echo clean; else echo leaked; fi' });
    },
    body => {
      assert.equal(result(body, "bash").trim(), "clean");
      return answer("Checked");
    },
  ]);
  assert.equal(await ben(["--yes", "-p", "Check"]), "Checked");
  done();
});

test("Anthropic receives both file results together and in call order", async t => {
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.equal(body.tools.find(tool => tool.name === "read").input_schema.type, "object");
      return {
        type: "message", role: "assistant", stop_reason: "tool_use",
        content: ["a", "b"].map(id => ({ type: "tool_use", id, name: "read", input: { path: id } })),
      };
    },
    body => {
      const last = body.messages.at(-1);
      assert.equal(last.role, "user");
      assert.deepEqual(last.content.map(block => [block.type, block.tool_use_id, block.content]),
        [["tool_result", "a", "first"], ["tool_result", "b", "second"]]);
      return { type: "message", role: "assistant", stop_reason: "end_turn",
        content: [{ type: "text", text: "Compared" }] };
    },
  ], "anthropic");
  writeFileSync(join(cwd, "a"), "first");
  writeFileSync(join(cwd, "b"), "second");
  assert.equal(await ben(["--read-only", "-p", "Compare"]), "Compared");
  done();
});

test("code mode sends only the script's selected output back to the model", async t => {
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.ok(toolNames(body).includes("codemode"));
      return call("codemode", { code: 'return (await tools.read({path: "note.txt"})).split("\\n")[1]' });
    },
    body => {
      assert.match(result(body, "codemode"), /selected/);
      assert.doesNotMatch(JSON.stringify(body.messages), /omitted line/);
      return answer("Filtered");
    },
  ]);
  writeFileSync(join(cwd, "note.txt"), "omitted line\nselected\n");
  assert.equal(await ben(["-p", "Extract"]), "Filtered");
  done();
});

test("a worker gets a fresh read-only context and reports its conclusion", async t => {
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.ok(toolNames(body).includes("subagent"));
      return call("subagent", { task: "Find the marker" });
    },
    body => {
      const tools = toolNames(body);
      assert.ok(tools.includes("read") && tools.includes("search"));
      assert.ok(tools.every(tool => ["list", "read", "search", "web_fetch"].includes(tool)));
      assert.match(body.messages.at(-1).content, /Find the marker/);
      assert.doesNotMatch(JSON.stringify(body.messages), /coordinator only/);
      return call("search", { query: "marker" });
    },
    body => {
      assert.match(result(body, "search"), /marker 713/);
      return answer("Worker found 713");
    },
    body => {
      assert.match(result(body, "subagent"), /Worker found 713/);
      assert.doesNotMatch(JSON.stringify(body.messages), /call-search/);
      return answer("Done");
    },
  ]);
  writeFileSync(join(cwd, "note.txt"), "marker 713");
  assert.equal(await ben(["--subagents", "-p", "coordinator only"]), "Done");
  done();
});

test("max turns prevents another model request after a tool call", async t => {
  const { ben, done } = await fixture(t, [() => call("list", { path: "." })]);
  await assert.rejects(ben(["--files", "--max-turns", "1", "-p", "Inspect"]), error =>
    Number.isInteger(error.code) && error.code > 0 && /turn|limit/i.test(error.stderr + error.stdout));
  done();
});

test("two workers overlap and results keep the coordinator's order", async t => {
  const started = Promise.withResolvers();
  let active = 0;
  async function worker(body) {
    assert.deepEqual(toolNames(body).sort(), ["list", "read", "search", "web_fetch"]);
    const title = body.messages.at(-1).content.split("\n").at(-1);
    if (++active === 2) started.resolve();
    const timeout = setTimeout(() => started.reject(new Error("workers were serialized")), 4000);
    try {
      await started.promise;
      return answer("finding " + title);
    } finally { clearTimeout(timeout); }
  }
  const { ben, done } = await fixture(t, [
    () => {
      const first = call("subagent", {task: "A"});
      const second = call("subagent", {task: "B"}).choices[0].message.tool_calls[0];
      second.id = "second";
      first.choices[0].message.tool_calls.push(second);
      return first;
    },
    worker, worker,
    body => {
      assert.deepEqual(body.messages.slice(-2).map(m => [m.tool_call_id, m.content]),
        [["call-subagent", "finding A"], ["second", "finding B"]]);
      return answer("joined");
    }
  ]);
  assert.equal(await ben(["--subagents", "-p", "Compare"]), "joined");
  done();
});

test("project instructions and skills load only with trust, plan cannot mutate", async t => {
  const { cwd, ben, done } = await fixture(t, [
    body => {
      assert.doesNotMatch(JSON.stringify(body.messages), /project phrase|my private skill/);
      assert.equal(body.messages[0].content, "use this base\n\nextra");
      return answer("skipped");
    },
    body => {
      assert.match(body.messages[0].content, /project phrase/);
      assert.match(body.messages.at(-1).content, /my private skill/);
      assert.deepEqual(toolNames(body).sort(), ["codemode", "list", "read", "search", "web_fetch"]);
      return answer("planned");
    }
  ]);
  writeFileSync(join(cwd, "AGENTS.md"), "project phrase");
  mkdirSync(join(cwd, ".ben/skills/plan"), {recursive: true});
  writeFileSync(join(cwd, ".ben/skills/plan/SKILL.md"), "my private skill");
  assert.equal(await ben(["--no-code-mode", "--system-prompt", "use this base", "--append-system-prompt", "extra", "-p", "go"]), "skipped");
  assert.equal(await ben(["--trust", "-y", "-p", "/plan go"]), "planned");
  done();
});

test("streamed call arguments are assembled before dispatch and UTF-8 fragments survive", async t => {
  const part = (delta, finish_reason = null) => ({choices: [{index: 0, delta, finish_reason}]});
  const { ben, cwd, done } = await fixture(t, [
    body => {
      assert.equal(body.stream, true);
      return [
        part({role: "assistant", tool_calls: [{index: 0, id: "call-read", type: "function",
          function: {name: "read", arguments: '{"path":'}}]}),
        part({tool_calls: [{index: 0, function: {arguments: '"a"}'}}]}),
        part({}, "tool_calls"), "[DONE]"
      ];
    },
    body => {
      assert.equal(result(body, "read"), "found");
      return [
        part({role: "assistant", content: "Hi 🐝"}),
        part({content: "!"}), part({}, "stop"), "[DONE]"
      ];
    },
  ]);
  writeFileSync(join(cwd, "a"), "found");
  const events = (await ben(["--files", "--json", "-p", "go"])).split("\n").map(line => JSON.parse(line));
  assert.equal(events.at(-1).content, "Hi 🐝!");
  assert.equal(events.filter(e => e.type === "delta").map(e => e.content).join(""), "Hi 🐝!");
  done();
});

test("incomplete streams never execute the pending command", async t => {
  const { ben, cwd, done } = await fixture(t, [
    () => [{choices: [{index: 0, delta: {role: "assistant", tool_calls: [{index: 0,
      id: "pending", type: "function", function: {name: "bash", arguments: '{"command":"touch blocked"}'}}]},
      finish_reason: "tool_calls"}]}],
  ]);
  await assert.rejects(ben(["--yes", "--json", "-p", "go"]), error => error.code > 0);
  assert.ok(!existsSync(join(cwd, "blocked")));
  done();
});

test("Anthropic streams text once in a conversation", async t => {
  const { ben, done } = await fixture(t, [
    body => {
      assert.equal(body.stream, true);
      return [
        {type: "message_start", message: {type: "message", role: "assistant", content: [], usage: {input_tokens: 3}}},
        {type: "content_block_start", index: 0, content_block: {type: "text", text: ""}},
        {type: "content_block_delta", index: 0, delta: {type: "text_delta", text: "Hello 🐝"}},
        {type: "content_block_stop", index: 0},
        {type: "message_delta", delta: {stop_reason: "end_turn"}, usage: {output_tokens: 2}},
        {type: "message_stop"},
      ];
    }
  ], "anthropic");
  assert.equal(await ben(["chat"], "hi\n/quit\n"), "Hello 🐝");
  done();
});

test("script permissions and state survive consecutive model calls", async t => {
  const { ben, cwd, done } = await fixture(t, [
    () => call("codemode", {code: 'store("n", 8); return "ready"'}),
    body => {
      assert.equal(result(body, "codemode"), "ready");
      const next = call("codemode", {code: `
        try { await tools.write({path:"blocked",content:"unapproved"}) }
        catch (err) { return [load("n"), err.message] }
      `});
      next.choices[0].message.tool_calls[0].id = "again";
      return next;
    },
    body => {
      const msg = body.messages.at(-1);
      assert.equal(msg.tool_call_id, "again");
      assert.match(msg.content, /8.*denied/i);
      return answer("approved nothing");
    },
  ]);
  assert.equal(await ben(["--code-mode", "-p", "go"]), "approved nothing");
  assert.ok(!existsSync(join(cwd, "blocked")));
  done();
});

test("persistent model and tool preferences stay out of clean runs", async t => {
  const { ben, done } = await fixture(t, []);
  assert.equal(await ben(["model", "custom-model"]), "openai · custom-model");
  assert.equal(await ben(["model"]), "openai · custom-model");
  assert.match(await ben(["tools"]), /codemode/);
  assert.equal(await ben(["tools", "disable", "files"]), "bash, web_fetch");
  assert.equal(await ben(["tools"]), "bash, web_fetch");
  assert.match(await ben(["--no-config", "tools"]), /codemode/);
  assert.match(await ben(["tools", "enable", "codemode"]), /codemode/);
  assert.match(await ben(["tools", "disable", "codemode"]), /write/);
  assert.doesNotMatch(await ben(["tools"]), /codemode/);
  done();
});

test("sessions are editable and rejected history cannot dispatch a tool", async t => {
  const { ben, cwd, done } = await fixture(t, [
    () => answer("old answer"),
    body => {
      assert.equal(body.messages.at(-2).content, "edited answer");
      return answer("new answer");
    }
  ]);
  assert.equal(await ben(["-p", "Initial question"]), "old answer");
  const list = await ben(["sessions"]);
  assert.match(list, /Initial question/);
  const id = list.split(" ")[0];
  const sessions = join(cwd, "..", ".ben", "sessions");
  const path = join(sessions, readdirSync(sessions)[0], id, "transcript.json");
  const messages = JSON.parse(readFileSync(path, "utf8"));
  messages[1].content = "edited answer";
  writeFileSync(path, JSON.stringify(messages));
  assert.equal(await ben(["resume", id, "-p", "Next question"]), "new answer");
  const unmatched = call("bash", {command:"touch blocked"}).choices[0].message;
  unmatched.content = "";
  messages.push(unmatched);
  writeFileSync(path, JSON.stringify(messages));
  await assert.rejects(ben(["--yes", "-c", "-p", "another question"]), /unmatched/i);
  assert.ok(!existsSync(join(cwd, "blocked")));
  done();
});

test("images are inline snapshots and are never reread from a saved path", async t => {
  const gif = "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==";
  const expected = [
    { type: "text", text: "describe" },
    { type: "image_url", image_url: { url: "data:image/gif;base64," + gif } },
  ];
  const { ben, cwd, done } = await fixture(t, [
    body => {
      assert.deepEqual(body.messages.at(-1).content, expected);
      assert.equal(body.reasoning_effort, "high");
      return answer("a pixel");
    },
    body => {
      assert.deepEqual(body.messages[1].content, expected);
      assert.equal(body.messages.at(-1).content, "again");
      return answer("still a pixel");
    },
  ]);
  writeFileSync(join(cwd, "image.gif"), Buffer.from(gif, "base64"));
  assert.equal(await ben(["--image", "image.gif", "--effort", "high", "-p", "describe"]), "a pixel");
  writeFileSync(join(cwd, "image.gif"), "private");
  assert.equal(await ben(["-c", "-p", "again"]), "still a pixel");
  await assert.rejects(ben(["--image", "image.gif", "-p", "no"]), /PNG/);
  done();
});

test("Gemini replays provider signatures with the original tool call", async t => {
  const extra = { google: { thought_signature: "opaque" } };
  const { ben, done } = await fixture(t, [
    body => {
      assert.equal(body.reasoning_effort, "low");
      const reply = call("list", {});
      reply.choices[0].message.tool_calls[0].extra_content = extra;
      return reply;
    },
    body => {
      assert.deepEqual(body.messages.at(-2).tool_calls[0].extra_content, extra);
      return answer("done");
    },
  ], "gemini");
  assert.equal(await ben(["--read-only", "--effort", "low", "-p", "list"]), "done");
  done();
});
