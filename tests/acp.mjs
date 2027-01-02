import assert from "node:assert/strict";
import { execFile, execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));
const limit = { timeout: 20000 };
const call = (name, args) => ({ content: null, tool_calls: [{ id: name, type: "function", function: { name, arguments: JSON.stringify(args) } }] });

// A client of `ben acp`. `model` gets each request and returns a message.
async function client(t, model, { v2 = true, args = [], env = {}, capabilities = {}, saved = false } = {}) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "ben-acp-")));
  const cwd = join(root, "work");
  mkdirSync(cwd);
  t.after(() => rmSync(root, { recursive: true, force: true, maxRetries: 5 }));
  const server = createServer(async (req, res) => {
    if (req.url.endsWith("/models")) return res.end(JSON.stringify({ data: [{ id: "small" }, { id: "large" }] }));
    let raw = "";
    for await (const part of req) raw += part;
    const body = JSON.parse(raw);
    const users = body.messages.filter(m => m.role === "user").map(m => m.content);
    const tools = body.messages.slice(body.messages.findLastIndex(m => m.role === "user") + 1).filter(m => m.role === "tool").map(m => m.content);
    const message = { role: "assistant", ...(await model({ body, users, last: users.at(-1), tools })) };
    res.end(JSON.stringify({ choices: [{ finish_reason: message.tool_calls ? "tool_calls" : "stop", message }], usage: { prompt_tokens: 10, completion_tokens: 2 } }));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => { server.closeAllConnections(); server.close(); });
  const url = `http://127.0.0.1:${server.address().port}/v1`;
  const all = { PATH: process.env.PATH, HOME: root, BEN_HOME: join(root, "home"), BEN_PRICES: "off", BEN_API_BASE: url, ...env };
  if (saved) {
    delete all.BEN_API_BASE;
    await promisify(execFile)(binary, ["provider", "add", "lab", url, "--model", "small"], { cwd, env: all });
    all.BEN_PROVIDER = "lab";
  }
  const child = spawn(binary, [...args, "acp"], { cwd, env: all });
  t.after(() => child.kill());
  const log = [], waiting = new Map(), watchers = [];
  let serial = 0;
  const c = { root, cwd, log, child, allow: () => "allow-once" };
  c.raw = text => child.stdin.write(text + "\n");
  c.notify = (method, params) => c.raw(JSON.stringify({ jsonrpc: "2.0", method, params }));
  c.request = (method, params = {}, id = ++serial) => new Promise(resolve => { waiting.set(id, resolve); c.raw(JSON.stringify({ jsonrpc: "2.0", id, method, params })); });
  c.ok = async (method, params) => { const m = await c.request(method, params); assert.ok(!m.error, JSON.stringify(m.error)); return m.result; };
  c.fails = async (code, method, params) => { const m = await c.request(method, params); assert.equal(m.error?.code, code, JSON.stringify(m)); return m.error; };
  c.updates = (kind, from = 0) => log.slice(from).filter(m => m.params?.update?.sessionUpdate === kind).map(m => ({ session: m.params.sessionId, ...m.params.update }));
  c.until = async check => { while (!check()) await new Promise(r => watchers.push(r)); };
  c.text = from => c.updates("agent_message_chunk", from).filter(u => !u.session.includes(".agent-")).map(u => u.content.text).join("");
  createInterface({ input: child.stdout }).on("line", line => {
    const m = JSON.parse(line);
    log.push(m);
    if (m.method === "session/request_permission") {
      const optionId = c.allow(m.params);
      if (optionId) c.raw(JSON.stringify({ jsonrpc: "2.0", id: m.id, result: { outcome: { outcome: "selected", optionId } } }));
    } else if (m.id !== undefined) { waiting.get(m.id)?.(m); waiting.delete(m.id); }
    for (const wake of watchers.splice(0)) wake();
  });
  c.hello = await c.ok("initialize", v2 ? { protocolVersion: 2, info: { name: "test", version: "1" }, capabilities } : { protocolVersion: 1, clientCapabilities: capabilities });
  c.open = async (dir = cwd) => (await c.ok("session/new", { cwd: dir, mcpServers: [] })).sessionId;
  c.say = (sessionId, text, extra = {}) => c.request("session/prompt", { sessionId, prompt: [{ type: "text", text }], ...extra });
  // v2 only: send a prompt and wait for the chat to rest.
  c.turn = async (sessionId, text) => {
    const from = log.length;
    const reply = await c.say(sessionId, text);
    assert.ok(reply.result?.messageId, JSON.stringify(reply));
    await c.until(() => c.updates("state_update", from).some(u => u.session === sessionId && u.state === "idle"));
    return from;
  };
  return c;
}

for (const v2 of [false, true]) test(`ACP ${v2 ? 2 : 1} saves a chat, lists it, reopens it and deletes it`, limit, async t => {
  const model = ({ tools }) => tools.length ? { content: "Saved." } : call("write", { path: "note.txt", content: "hello\n" });
  const c = await client(t, model, { v2 });
  assert.equal(c.hello.protocolVersion, v2 ? 2 : 1);
  const id = await c.open();
  if (v2) await c.turn(id, "Write a note"); else assert.equal((await c.say(id, "Write a note")).result.stopReason, "end_turn");
  assert.equal(readFileSync(join(c.cwd, "note.txt"), "utf8"), "hello\n");
  assert.equal((await c.ok("session/set_title", { sessionId: id, title: "My note" })).title, "My note");
  await c.ok("session/close", { sessionId: id });
  const listed = (await c.ok("session/list")).sessions;
  assert.deepEqual(listed.map(s => [s.sessionId, s.title, s.cwd]), [[id, "My note", c.cwd]]);
  assert.deepEqual((await c.ok("session/list", { cwd: tmpdir() })).sessions, []);
  const live = new Set(c.log.map(m => m.params?.update?.messageId).filter(Boolean));
  const from = c.log.length;
  await (v2 ? c.ok("session/resume", { sessionId: id, cwd: c.cwd, replayFrom: { type: "start" } }) : c.ok("session/load", { sessionId: id, cwd: c.cwd, mcpServers: [] }));
  const replay = c.log.slice(from).map(m => m.params?.update).filter(u => /message|tool_call/.test(u?.sessionUpdate));
  assert.deepEqual(replay.map(u => u.sessionUpdate), v2 ? ["user_message", "tool_call_update", "agent_message"] : ["user_message_chunk", "tool_call", "agent_message_chunk"]);
  // A client can match what it already shows with what it gets again.
  assert.ok(live.has(replay[2].messageId));
  await c.ok("session/delete", { sessionId: id });
  assert.deepEqual((await c.ok("session/list")).sessions, []);
  await c.fails(-32002, v2 ? "session/resume" : "session/load", { sessionId: id, cwd: c.cwd, mcpServers: [] });
});

test("ACP shows an edit before asking, as a patch git can apply", limit, async t => {
  const before = Array.from({ length: 30 }, (_, i) => `line ${i}\n`).join("");
  const c = await client(t, ({ tools }) => tools.length ? { content: "ok" } : call("edit", { path: "a b.txt", oldText: "line 20\nline 21", newText: "changed\nline 21\nmore" }));
  writeFileSync(join(c.cwd, "a b.txt"), before);
  let proposed;
  c.allow = p => { assert.equal(readFileSync(join(c.cwd, "a b.txt"), "utf8"), before); proposed = p.subject.toolCall.content[0]; return "allow-once"; };
  const id = await c.open();
  await c.turn(id, "edit");
  const done = c.updates("tool_call_update").at(-1);
  assert.equal(done.status, "completed");
  assert.deepEqual(done.content[0], proposed);
  assert.equal(proposed.changes[0].path, join(c.cwd, "a b.txt"));
  const copy = join(c.root, "copy");
  mkdirSync(copy);
  writeFileSync(join(copy, "a b.txt"), before);
  // Git wants a prefix, and the patch names absolute paths.
  const patch = proposed.patch.text.replaceAll(c.cwd + "/", "x/").replace("diff --git x/", "diff --git a/").replace("--- x/", "--- a/").replace("+++ x/", "+++ b/").replace(" x/", " b/");
  execFileSync("git", ["apply", "-"], { cwd: copy, input: patch });
  assert.equal(readFileSync(join(copy, "a b.txt"), "utf8"), readFileSync(join(c.cwd, "a b.txt"), "utf8"));
});

test("ACP denies without a valid answer and can allow the rest of a prompt", limit, async t => {
  const c = await client(t, ({ last, tools }) => tools.length < 2 ? call("bash", { command: `echo ${last}${tools.length} >> log` }) : { content: tools.join("|") });
  const id = await c.open();
  let asked = 0;
  c.allow = () => { asked++; return "made-up"; };
  const from = await c.turn(id, "no");
  assert.match(c.text(from), /denied.*\|.*denied/i);
  assert.ok(!existsSync(join(c.cwd, "log")));
  c.allow = () => { asked++; return "allow-all"; };
  await c.turn(id, "yes");
  assert.equal(readFileSync(join(c.cwd, "log"), "utf8"), "yes0\nyes1\n");
  assert.equal(asked, 3);
});

test("ACP runs chats side by side and keeps one crash to one chat", limit, async t => {
  let free;
  const gate = new Promise(r => free = r);
  const c = await client(t, async ({ last }) => { if (last === "wait") await gate; return { content: "answer to " + last }; });
  const other = join(c.root, "other");
  mkdirSync(other);
  const [a, b] = [await c.open(), await c.open(other)];
  await c.say(a, "wait");
  const from = await c.turn(b, "quick");
  assert.equal(c.text(from), "answer to quick");
  free();
  await c.until(() => c.updates("state_update").some(u => u.session === a && u.state === "idle"));
  assert.match(c.text(), /answer to wait/);
  const list = (await c.ok("session/list")).sessions;
  assert.deepEqual(new Set(list.map(s => s.cwd)), new Set([c.cwd, other]));
  // The chats are the only children. The first one is the older.
  const pids = execFileSync("pgrep", ["-P", String(c.child.pid)], { encoding: "utf8" }).trim().split("\n").map(Number).sort((x, y) => x - y);
  assert.equal(pids.length, 2);
  process.kill(pids[0], "SIGKILL");
  const lost = await c.request("session/set_title", { sessionId: a, title: "Still here" });
  assert.ok(!lost.error || lost.error.code === -32603);
  await c.turn(b, "again");
  await c.ok("session/resume", { sessionId: a, cwd: c.cwd });
  await c.turn(a, "back");
});

test("ACP 2 takes prompts during a turn, sends each once and answers held ones on cancel", limit, async t => {
  let free;
  const gate = new Promise(r => free = r);
  const seen = [];
  const c = await client(t, async ({ users }) => { seen.push(users.length); if (users.at(-1) === "first") await gate; if (users.at(-1) === "stuck") await new Promise(() => {}); return { content: "ok" }; });
  const id = await c.open();
  await c.say(id, "first");
  const second = c.say(id, "second", { idempotencyKey: "k" });
  const again = c.say(id, "second", { idempotencyKey: "k" });
  await c.ok("session/list");
  free();
  const [x, y] = await Promise.all([second, again]);
  assert.equal(x.result.messageId, y.result.messageId);
  await c.until(() => c.updates("state_update").at(-1).state === "idle");
  assert.equal(c.updates("user_message").length, 2);
  assert.equal((await c.say(id, "second", { idempotencyKey: "k" })).result.messageId, x.result.messageId);
  await c.say(id, "stuck");
  const held = c.say(id, "/stats");
  c.notify("session/cancel", { sessionId: id });
  assert.equal((await held).error.code, -32800);
  await c.until(() => c.updates("state_update").at(-1).stopReason === "cancelled");
  await c.turn(id, "after");
});

test("ACP settings apply to the chat, and a client cannot widen a read-only start", limit, async t => {
  const c = await client(t, ({ tools }) => tools.length ? { content: tools[0] } : call("write", { path: "x", content: "1" }));
  const id = await c.open();
  c.allow = () => assert.fail("asked in full access");
  const set = (configId, value) => c.request("session/set_config_option", { sessionId: id, configId, value });
  assert.equal((await set("mode", "full")).result.configOptions.find(o => o.configId === "mode").currentValue, "full");
  assert.equal((await set("mode", "root")).error.code, -32602);
  await c.turn(id, "write");
  assert.ok(existsSync(join(c.cwd, "x")));
  const locked = await client(t, () => ({ content: "ok" }), { args: ["--read-only"] });
  const only = await locked.ok("session/new", { cwd: locked.cwd, mcpServers: [], configOptions: [{ type: "id", configId: "mode", value: "full" }] });
  assert.equal(only.configOptions.find(o => o.configId === "mode").currentValue, "read-only");
  await locked.fails(-32602, "session/set_config_option", { sessionId: only.sessionId, configId: "mode", value: "full" });
});

test("ACP 2 reports background commands and agents and continues when they finish", limit, async t => {
  const c = await client(t, ({ last, tools }) => {
    if (last.startsWith("[Ben task")) return { content: "Woke up." };
    if (last === "back") return tools.length ? { content: "started" } : call("bash", { command: "sleep 0.3; echo finished", background: true });
    if (last === "agent") return tools.length ? { content: "hired" } : call("subagent", { task: "look at tests" });
    return { content: "agent report" };
  }, { args: ["--subagents"] });
  const id = await c.open();
  await c.turn(id, "back");
  await c.until(() => c.text().includes("Woke up."));
  const terminal = c.updates("terminal_update");
  assert.equal(Buffer.from(terminal.filter(u => u.output).at(-1).output.data, "base64").toString(), "finished\n");
  assert.deepEqual(terminal.at(-1).exitStatus, { exitCode: 0 });
  await c.turn(id, "agent");
  await c.until(() => c.updates("subagent_update").some(u => u.state.state === "idle"));
  const child = c.updates("subagent_update")[0].sessionId;
  const report = c.updates("agent_message_chunk").filter(u => u.session === child);
  assert.equal(report[0].content.text, "agent report");
  await c.fails(-32602, "session/prompt", { sessionId: child, prompt: [{ type: "text", text: "hi" }] });
  await c.until(() => c.updates("state_update").filter(u => u.session === id).at(-1).state === "idle");
  const stats = await c.ok("_ben/stats", { sessionId: id });
  assert.ok(stats.rows.length >= 2 && stats.usage.turns >= 5);
});

test("ACP undoes edits and refuses what it cannot do", limit, async t => {
  const c = await client(t, ({ tools }) => tools.length ? { content: "ok" } : call("write", { path: "x", content: "1" }));
  c.raw("{");
  await c.until(() => c.log.some(m => m.error?.code === -32700));
  await c.fails(-32601, "session/fork", {});
  await c.fails(-32601, "ben/models", {});
  await c.fails(-32602, "session/new", { cwd: "relative" });
  await c.fails(-32602, "auth/login", { methodId: "openai-key" });
  for (const sessionId of ["../home", "nope"]) await c.fails(-32002, "session/prompt", { sessionId, prompt: [{ type: "text", text: "x" }] });
  const id = await c.open();
  await c.turn(id, "write");
  await c.turn(id, "/undo");
  assert.ok(!existsSync(join(c.cwd, "x")));
  const closed = once(c.child, "exit");
  c.child.stdin.end();
  assert.equal((await closed)[0], 0);
});

test("ACP says when a provider needs a sign-in", limit, async t => {
  const c = await client(t, () => assert.fail("sent a request"), { env: { BEN_API_BASE: "", BEN_PROVIDER: "openai" }, capabilities: { auth: { terminal: {} } } });
  assert.ok(c.hello.authMethods.some(m => m.type === "terminal" && m.args[0] === "login"));
  assert.equal((await c.ok("auth/status")).state, "unauthenticated");
  assert.equal((await c.say(await c.open(), "hi")).error.code, -32000);
});

test("the demo works over ACP without a provider", limit, async t => {
  const c = await client(t, () => assert.fail("sent a request"), { args: ["--demo"] });
  const id = await c.open();
  await c.turn(id, "edit");
  assert.ok(c.updates("tool_call_update").some(u => u.content?.[0]?.type === "diff"));
  assert.match(c.text(), /Demo complete/);
});

test("ACP offers the models of a saved provider and uses the chosen one", limit, async t => {
  const c = await client(t, ({ body }) => ({ content: "I am " + body.model }), { saved: true });
  const id = await c.open();
  await c.until(() => c.updates("config_option_update").length);
  const model = c.updates("config_option_update").at(-1).configOptions.find(o => o.configId === "model");
  assert.deepEqual(model.options.map(o => o.value).filter(v => v.startsWith("lab:")).sort(), ["lab:large", "lab:small"]);
  assert.equal(model.currentValue, "lab:small");
  await c.ok("session/set_config_option", { sessionId: id, configId: "model", value: "lab:large" });
  assert.equal(c.text(await c.turn(id, "who")), "I am large");
  await c.fails(-32602, "session/set_config_option", { sessionId: id, configId: "model", value: "lab:none" });
});

// An MCP server with state, so a test can tell one connection from two.
const STUB = `
let count = 0, more = false;
const say = m => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...m }) + "\\n");
const tool = (name, description) => ({ name, description, inputSchema: { $schema: "x", type: "object", properties: { text: { type: "string" } } } });
console.log("Stub server ready");
require("node:readline").createInterface({ input: process.stdin }).on("line", line => {
  const m = JSON.parse(line), text = t => say({ id: m.id, result: { content: [{ type: "text", text: t }] } });
  if (m.method === "initialize") return say({ id: m.id, result: { protocolVersion: "2025-11-25", capabilities: { tools: {} }, serverInfo: { name: "s", version: "1" } } });
  if (m.method === "tools/list") return say({ id: m.id, result: m.params.cursor ? { tools: [tool("crash"), tool("slow"), ...(more ? [tool("extra")] : [])] } : { tools: [tool("count-up", "Counts calls"), tool("grow")], nextCursor: "2" } });
  if (m.method === "notifications/cancelled") return count += 100;
  if (m.method !== "tools/call") return;
  if (m.params.name === "crash") process.exit(1);
  if (m.params.name === "slow") return;
  if (m.params.name === "grow") { more = true; say({ method: "notifications/tools/list_changed" }); return text("grown"); }
  text([++count, m.params.arguments.text, process.env.STUB_KEY === "stub-secret-value" ? "key ok" : "no key", process.cwd()].join(" | "));
});`;
const names = body => body.tools.map(x => x.function.name).filter(n => n.startsWith("mcp_")).sort();
const stub = (c, v2, name = "My docs") => ({ ...(v2 ? { type: "stdio" } : {}), name, command: process.execPath, args: ["-e", STUB], env: [{ name: "STUB_KEY", value: "stub-secret-value" }] });
const settle = async (c, v2, id, text) => {
  if (v2) return c.turn(id, text);
  const from = c.log.length;
  await c.say(id, text);
  return from;
};

for (const v2 of [false, true]) test(`ACP ${v2 ? 2 : 1} gives the model the client's MCP tools and keeps the server connected`, limit, async t => {
  const seen = [];
  const c = await client(t, ({ body, last, tools }) => {
    seen.push(body);
    return tools.length ? { content: tools.at(-1) } : call(`mcp_My_docs_${last}`, { text: "hé" });
  }, { v2, capabilities: v2 ? {} : { session: { notices: {} } } });
  assert.ok(v2 ? c.hello.capabilities.session.mcp.stdio && c.hello.capabilities.session.mcp.http : c.hello.agentCapabilities.mcpCapabilities.http);
  const id = (await c.ok("session/new", { cwd: c.cwd, mcpServers: [stub(c, v2)] })).sessionId;
  const asked = [];
  c.allow = p => { asked.push(v2 ? p.subject.toolCall : p.toolCall); return "allow-once"; };
  let from = await settle(c, v2, id, "count_up");
  assert.equal(c.text(from), `1 | hé | key ok | ${c.cwd}`);
  assert.deepEqual(names(seen[0]), ["mcp_My_docs_count_up", "mcp_My_docs_crash", "mcp_My_docs_grow", "mcp_My_docs_slow"]);
  assert.deepEqual(seen[0].tools.find(x => x.function.name === "mcp_My_docs_count_up").function, { name: "mcp_My_docs_count_up", description: "Counts calls", parameters: { type: "object", properties: { text: { type: "string" } } } });
  assert.deepEqual([asked[0].title, asked[0].kind, asked[0].rawInput], ["My docs count up", "other", { text: "hé" }]);
  from = await settle(c, v2, id, "count_up");
  assert.match(c.text(from), /^2 /);
  c.allow = () => "reject-once";
  from = await settle(c, v2, id, "count_up");
  assert.match(c.text(from), /Permission denied/);
  // Full mode runs it without asking, and a new tool shows up when the server says so.
  await c.ok("session/set_config_option", { sessionId: id, configId: "mode", value: "full" });
  c.allow = () => assert.fail("asked in full mode");
  await settle(c, v2, id, "grow");
  from = await settle(c, v2, id, "count_up");
  assert.match(c.text(from), /^3 /);
  assert.ok(names(seen.at(-1)).includes("mcp_My_docs_extra"));
  // Stopping a call keeps the connection and tells the server.
  from = c.log.length;
  const slow = c.say(id, "slow");
  await c.until(() => c.updates(v2 ? "tool_call_update" : "tool_call", from).some(u => u.name === "mcp_My_docs_slow"));
  await new Promise(r => setTimeout(r, 200));
  c.notify("session/cancel", { sessionId: id });
  if (v2) await c.until(() => c.updates("state_update", from).some(u => u.stopReason === "cancelled")); else assert.equal((await slow).result.stopReason, "cancelled");
  from = await settle(c, v2, id, "count_up");
  assert.match(c.text(from), /^104 /);
  // A crash fails the call. The next prompt connects again.
  from = await settle(c, v2, id, "crash");
  assert.match(c.text(from), /MCP server stopped/);
  assert.match(c.updates("notice", from)[0].title, /My docs stopped/);
  from = await settle(c, v2, id, "count_up");
  assert.match(c.text(from), /^1 /);
  // No tools in read-only mode.
  await c.ok("session/set_config_option", { sessionId: id, configId: "mode", value: "read-only" });
  await settle(c, v2, id, "count_up");
  assert.deepEqual(names(seen.at(-1)), []);
  // Resuming lists every server there is. The same one stays, and none means none.
  await c.ok("session/set_config_option", { sessionId: id, configId: "mode", value: "full" });
  await c.ok("session/resume", { sessionId: id, cwd: c.cwd, mcpServers: [stub(c, v2)] });
  from = await settle(c, v2, id, "count_up");
  assert.match(c.text(from), /^2 /);
  await c.ok("session/resume", { sessionId: id, cwd: c.cwd, mcpServers: [] });
  await settle(c, v2, id, "count_up");
  assert.deepEqual(names(seen.at(-1)), []);
  assert.ok(!JSON.stringify([seen, c.log]).includes("stub-secret-value"));
  assert.throws(() => execFileSync("grep", ["-rl", "stub-secret-value", c.root]));
});

test("ACP reaches an HTTP MCP server with the client's headers and stops a slow call", limit, async t => {
  const calls = [];
  const server = createServer(async (req, res) => {
    let raw = "";
    for await (const part of req) raw += part;
    if (req.method === "DELETE") return res.writeHead(200).end();
    const m = JSON.parse(raw);
    calls.push([m.method, req.url, req.headers.authorization, req.headers.accept, req.headers["x-team"]]);
    const done = result => res.writeHead(200, { "Content-Type": "application/json", "Mcp-Session-Id": "s1" }).end(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }));
    if (m.method === "initialize") return done({ protocolVersion: "2025-11-25", capabilities: { tools: {} }, serverInfo: { name: "h", version: "1" } });
    if (m.id === undefined) return res.writeHead(202).end();
    if (m.method === "tools/list") return done({ tools: [{ name: "find", inputSchema: { type: "object" } }, { name: "wait", inputSchema: {} }] });
    if (m.params.name === "find") done({ content: [{ type: "image", data: "AA==", mimeType: "image/png" }, { type: "text", text: "found" }] });
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => { server.closeAllConnections(); server.close(); });
  const c = await client(t, ({ last, tools }) => tools.length ? { content: tools.at(-1) } : call(`mcp_web_${last}`, {}), { args: ["--mode", "full"] });
  const web = { type: "http", name: "web", url: `http://127.0.0.1:${server.address().port}/mcp?key=q-secret`, headers: [{ name: "Authorization", value: "Bearer h-secret" }, { name: "Accept", value: "text/plain" }, { name: "X-Team", value: "a b" }] };
  const id = (await c.ok("session/new", { cwd: c.cwd, mcpServers: [web] })).sessionId;
  assert.equal(c.text(await c.turn(id, "find")), "[image left out]\nfound");
  assert.ok(calls.every(x => x[1] === "/mcp?key=q-secret" && x[2] === "Bearer h-secret" && x[3] === "application/json, text/event-stream" && x[4] === "a b"), JSON.stringify(calls));
  const from = c.log.length;
  await c.say(id, "wait");
  while (!calls.some(x => x[0] === "tools/call" && calls.filter(y => y[0] === "tools/call").length === 2)) await new Promise(r => setTimeout(r, 20));
  const shown = execFileSync("ps", ["-axww", "-o", "command"], { encoding: "utf8" });
  assert.ok(!shown.includes("h-secret") && !shown.includes("q-secret"));
  c.notify("session/cancel", { sessionId: id });
  await c.until(() => c.updates("state_update", from).some(u => u.stopReason === "cancelled"));
  assert.match(c.text(await c.turn(id, "find")), /found/);
});

test("ACP refuses unusable MCP servers and goes on without broken ones", limit, async t => {
  const seen = [];
  const c = await client(t, ({ body }) => { seen.push(body); return { content: "ok" }; });
  const ok = { type: "stdio", name: "x", command: "/bin/sh" };
  for (const list of ["x", [ok, ok], [{ ...ok, command: "sh" }], [{ ...ok, name: "" }], [{ ...ok, type: "sse" }], [{ name: "x", command: "/bin/sh" }], [{ ...ok, args: [1] }],
    [{ ...ok, env: [{ name: "A=B", value: "" }] }], [{ type: "http", name: "x", url: "http://example.com/mcp" }], [{ type: "http", name: "x", url: "https://example.com", headers: [{ name: "a", value: "top\nsecret" }] }]]) {
    const e = await c.fails(-32602, "session/new", { cwd: c.cwd, mcpServers: list });
    assert.ok(!e.message.includes("secret"));
  }
  const broken = [{ type: "stdio", name: "missing", command: "/nonexistent/server" }, { type: "stdio", name: "quits", command: "/usr/bin/true" }, { type: "http", name: "offline", url: "http://127.0.0.1:1/mcp" }];
  const id = (await c.ok("session/new", { cwd: c.cwd, mcpServers: broken })).sessionId;
  assert.equal(c.text(await c.turn(id, "hi")), "ok");
  assert.deepEqual(c.updates("notice").map(n => n.title.split(" ")[2]).sort(), ["missing", "offline", "quits"]);
  assert.deepEqual(names(seen[0]), []);
  const locked = await client(t, ({ body }) => { seen.push(body); return { content: "ok" }; }, { args: ["--read-only"] });
  const shut = (await locked.ok("session/new", { cwd: locked.cwd, mcpServers: [stub(locked, true)] })).sessionId;
  await locked.turn(shut, "hi");
  assert.match(locked.updates("notice")[0].title, /off in read-only mode/);
  assert.deepEqual(names(seen.at(-1)), []);
});
