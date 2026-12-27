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
  const configure = mcpServers => writeFileSync(join(cwd, "mcp.json"), JSON.stringify({ mcpServers }));
  return { cwd, env, run, configure };
}

const ready = { protocolVersion: "2025-11-25", capabilities: { tools: {} }, serverInfo: { name: "stub", version: "1" } };

test("MCP stdio negotiates, handles pings and notifications, and preserves argument JSON", async t => {
  const { configure, run, cwd } = fixture(t);
  const script = join(cwd, "stub.mjs");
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
  configure({ example: { command: process.execPath, args: [script] } });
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
      respond(JSON.parse(Buffer.concat(chunks).toString()), req, res);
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
  const { run, configure } = fixture(t);
  const url = await serve(t, (msg, req, res) => {
    assert.equal(req.headers.authorization, "Bearer synthetic");
    const response = result => JSON.stringify({ jsonrpc: "2.0", id: msg.id, result });
    if (msg.method === "initialize") {
      res.writeHead(200, { "Content-Type": "application/json", "Mcp-Session-Id": "session-1" }).end(response(ready));
      return;
    }
    assert.equal(req.headers["mcp-session-id"], "session-1");
    assert.equal(req.headers["mcp-protocol-version"], ready.protocolVersion);
    if (msg.method === "notifications/initialized") return res.writeHead(202).end();
    assert.equal(msg.method, "tools/list");
    res.writeHead(200, { "Content-Type": "text/event-stream; charset=utf-8" });
    res.write("event: message\r\ndata: " + response({ tools: [] }) + "\r\n\r\n");
  });
  configure({ example: { url, bearer_env: "PRIVATE_TOKEN" } });
  assert.deepEqual(JSON.parse(await run("mcp", "tools", "example")), { tools: [] });
});
