import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));

function fixture(t) {
  const cwd = mkdtempSync(join(tmpdir(), "ben-protocols-"));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const env = { PATH: process.env.PATH, HOME: cwd, BEN_HOME: cwd, PRIVATE_TOKEN: "synthetic" };
  const run = async (...args) => (await promisify(execFile)(binary, args, { env, cwd, timeout: 8000 })).stdout.trim();
  return { cwd, env, run };
}

const ready = { protocolVersion: "2025-11-25", capabilities: { tools: {} }, serverInfo: { name: "stub", version: "1" } };

test("MCP stdio negotiates, handles pings and notifications, and preserves argument JSON", async t => {
  const { run, cwd } = fixture(t);
  const script = join(cwd, "stub server.mjs");
  writeFileSync(script, `
    import { createInterface } from "node:readline";
    import assert from "node:assert/strict";
    const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
    const read = async () => JSON.parse((await lines.next()).value);
    const send = o => console.log(JSON.stringify({ jsonrpc: "2.0", ...o }));
    assert.equal(process.env.PRIVATE_TOKEN, undefined);
    const init = await read();
    assert.equal(init.method, "initialize");
    send({id:"check", method:"ping"});
    assert.deepEqual((await read()).result, {});
    send({id:init.id, result:${JSON.stringify(ready)}});
    assert.equal((await read()).method, "notifications/initialized");
    const req = await read();
    send({method:"notifications/tools/list_changed"});
    if (req.method === "tools/list") send({id:req.id, result:{tools:[{name:"echo"}]}});
    else send({id:req.id, result:{content:[{type:"text",text:req.params.arguments.text}]}});
  `);
  await run("mcp", "add", "--transport", "stdio", "example", "--", process.execPath, script);
  assert.equal(await run("mcp", "servers"), "example");
  assert.deepEqual(JSON.parse(await run("mcp", "tools", "example")), { tools: [{ name: "echo" }] });
  const result = await run("mcp", "call", "example", "echo", JSON.stringify({ text: "hello 🐝\nworld" }));
  assert.equal(JSON.parse(result).content[0].text, "hello 🐝\nworld");
});

async function serve(t, respond) {
  let failure;
  const server = createServer(async (req, res) => {
    try {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      respond(req.method === "DELETE" ? {} : JSON.parse(Buffer.concat(chunks).toString()), req, res);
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
    if (failure) throw failure;
  });
  return "http://127.0.0.1:" + server.address().port;
}

test("MCP HTTP negotiates session and version headers and handles an open event stream", async t => {
  const { run } = fixture(t);
  let closed = false;
  const url = await serve(t, (msg, req, res) => {
    assert.equal(req.headers.authorization, "Bearer synthetic");
    const response = result => JSON.stringify({ jsonrpc: "2.0", id: msg.id, result });
    if (msg.method === "initialize") {
      res.writeHead(200, { "Content-Type": "application/json", "Mcp-Session-Id": "session-1" }).end(response(ready));
      return;
    }
    assert.equal(req.headers["mcp-session-id"], "session-1");
    assert.equal(req.headers["mcp-protocol-version"], ready.protocolVersion);
    if (req.method === "DELETE") {
      closed = true;
      return res.writeHead(204).end();
    }
    if (msg.method === "notifications/initialized") return res.writeHead(202).end();
    assert.equal(msg.method, "tools/list");
    res.writeHead(200, { "Content-Type": "text/event-stream; charset=utf-8" });
    res.write("event: message\r\ndata: " + response({ tools: [] }) + "\r\n\r\n");
  });
  await run("mcp", "add", "--transport", "http", "--bearer-env", "PRIVATE_TOKEN", "example", url);
  assert.match(await run("mcp", "reload", "example"), /example · http/);
  assert.deepEqual(JSON.parse(await run("mcp", "tools", "example")), { tools: [] });
  assert.ok(closed);
});

async function editor(t, respond, args = []) {
  const { env, cwd } = fixture(t);
  env.BEN_API_BASE = await serve(t, respond);
  const child = spawn(binary, ["acp", ...args], { cwd, env });
  const reader = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  let errors = "";
  child.stderr.on("data", data => { errors += data; });
  t.after(() => child.kill());
  function send(msg) {
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", ...msg }) + "\n");
  }
  async function next(expectError = false) {
    const { value } = await reader.next();
    assert.ok(value, "ACP agent disconnected " + errors);
    const msg = JSON.parse(value);
    assert.equal(msg.jsonrpc, "2.0");
    if (!expectError) assert.ifError(msg.error && new Error(msg.error.message));
    // Updates about the chat itself may come at any time.
    if (/^(available_commands|config_option|current_mode|session_info|usage)_update$/.test(msg.params?.update?.sessionUpdate)) return next(expectError);
    return msg;
  }
  send({ id: 0, method: "initialize", params: { protocolVersion: 1, clientCapabilities: {} } });
  assert.equal((await next()).result.protocolVersion, 1);
  send({ id: "s", method: "session/new", params: { cwd, mcpServers: [] } });
  const { sessionId } = (await next()).result;
  assert.ok(sessionId);
  const prompt = (id, text) => send({ id, method: "session/prompt", params: { sessionId, prompt: [{ type: "text", text }] } });
  const cancel = () => send({ method: "session/cancel", params: { sessionId } });
  return { send, next, prompt, cancel };
}

test("ACP correlates editor approvals with tool calls, preserving independent permissions", { timeout: 8000 }, async t => {
  let round = 0;
  const { send, next, prompt } = await editor(t, (body, req, res) => {
    const reply = message => res.end(JSON.stringify({ choices: [{ finish_reason: message.tool_calls ? "tool_calls" : "stop", message: { role: "assistant", ...message } }] }));
    if (round++ === 0) {
      reply({ content: "", tool_calls: ["a", "b"].map(id => ({
        id, type: "function", function: { name: "bash", arguments: JSON.stringify({ command: "printf " + id }) }
      })) });
    } else {
      assert.match(body.messages.at(-2).content, /Permission denied/);
      assert.equal(body.messages.at(-1).content, "b");
      reply({ content: "done" });
    }
  });
  prompt(10, "try both");
  let calls = 0;
  let output = "";
  for (;;) {
    const msg = await next();
    if (msg.id === 10) {
      assert.equal(msg.result.stopReason, "end_turn");
      break;
    }
    if (msg.method === "session/request_permission") {
      const allow = id => ({ id, result: { outcome: { outcome: "selected", optionId: "allow-once" } } });
      assert.match(msg.params.toolCall.title, /printf/);
      send(allow("stale"));
      send(calls++ === 0 ? { id: msg.id, result: { outcome: { outcome: "cancelled" } } } : allow(msg.id));
    } else if (msg.params.update.sessionUpdate === "agent_message_chunk") {
      output += msg.params.update.content.text;
    }
  }
  assert.equal(output, "done");
  assert.equal(calls, 2);
});

test("ACP auto mode only applies in its launch directory and requests only Bash approval", { timeout: 8000 }, async t => {
  let round = 0;
  const { send, next, prompt } = await editor(t, (body, req, res) => {
    const call = (name, args) => ({
      id: name, type: "function", function: { name, arguments: JSON.stringify(args) }
    });
    const message = { role: "assistant", content: "done" };
    if (round++ === 0) {
      message.content = null;
      message.tool_calls = [
        call("write", { path: "note", content: "changed" }),
        call("bash", { command: "printf command" }),
      ];
    } else {
      assert.match(body.messages.at(-2).content, /Wrote .*note/);
      assert.match(body.messages.at(-1).content, /Permission denied/);
    }
    res.end(JSON.stringify({ choices: [{ finish_reason: message.tool_calls ? "tool_calls" : "stop", message }] }));
  }, ["--mode", "auto"]);
  send({ id: 8, method: "session/new", params: { cwd: tmpdir(), mcpServers: [] } });
  assert.equal((await next()).result.modes.currentModeId, "ask");
  prompt(9, "try tools");
  let approvals = 0;
  for (;;) {
    const msg = await next();
    if (msg.id === 9) break;
    if (msg.method !== "session/request_permission") continue;
    assert.match(msg.params.toolCall.title, /printf command/);
    send({ id: msg.id, result: { outcome: { outcome: "cancelled" } } });
    approvals++;
  }
  assert.equal(approvals, 1);
  assert.equal(round, 2);
});

test("ACP streams text, interrupts a blocked turn and preserves prior history", { timeout: 8000 }, async t => {
  let round = 0;
  const { next, prompt, cancel } = await editor(t, (body, req, res) => {
    assert.equal(body.stream, true);
    res.writeHead(200, { "content-type": "text/event-stream" });
    const text = ["first", "partial", "complete"][round];
    if (round === 2) assert.ok(body.messages.some(msg => msg.content === "first"));
    const part = { choices: [{ index: 0, delta: { content: text }, finish_reason: null }] };
    res.write("data: " + JSON.stringify(part) + "\n\n");
    if (round++ === 1) return;
    res.end('data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n');
  });
  prompt(4, "one");
  assert.equal((await next()).params.update.content.text, "first");
  assert.equal((await next()).result.stopReason, "end_turn");
  prompt(5, "two");
  assert.equal((await next()).params.update.content.text, "partial");
  cancel();
  assert.equal((await next()).result.stopReason, "cancelled");
  prompt(6, "three");
  assert.equal((await next()).params.update.content.text, "complete");
  assert.equal((await next()).result.stopReason, "end_turn");
});
