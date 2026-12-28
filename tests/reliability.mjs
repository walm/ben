// Run with node --test tests/reliability.mjs after building ./ben.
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
const pricing = ["--input-price", "2", "--output-price", "4", "--context-window", "100"];
const usage = { prompt_tokens: 80, completion_tokens: 12, prompt_tokens_details: { cached_tokens: 40 } };
const answer = { choices: [{ finish_reason: "stop", message: { role: "assistant", content: "ready" } }], usage };

async function fixture(t, replies) {
  const root = mkdtempSync(join(tmpdir(), "ben-usage-"));
  const home = join(root, "store");
  const cwd = join(root, "project");
  mkdirSync(cwd);
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const requests = [];
  const server = createServer(async (req, res) => {
    const data = [];
    for await (const chunk of req) data.push(chunk);
    requests.push(JSON.parse(Buffer.concat(data)));
    const reply = replies.shift() ?? [400, {}];
    const [status, payload, headers] = typeof reply === "function" ? reply() : reply;
    res.writeHead(status, headers);
    res.end(typeof payload === "string" ? payload : JSON.stringify(payload));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const env = { HOME: root, BEN_HOME: home, PATH: process.env.PATH, NO_COLOR: "1" };
  const args = ["--api-base", "http://127.0.0.1:" + server.address().port + "/v1"];
  function ben(...flags) {
    return run(binary, [...args, ...flags], { cwd, env, timeout: 8000 });
  }
  function session() {
    const projects = join(home, "sessions");
    const dir = join(projects, readdirSync(projects)[0]);
    return join(dir, readdirSync(dir)[0]);
  }
  return { ben, requests, session, cwd };
}

test("a transient failure retries without repeating output, usage survives resume", async t => {
  const { ben, requests } = await fixture(t, [
    [503, {}, { "Retry-After": "1" }], [200, answer], [200, answer],
  ]);
  const result = await ben(...pricing, "-p", "one");
  assert.match(result.stderr, /Retrying in 1000 ms/);
  assert.match(result.stderr, /Context 92%/);
  assert.equal(result.stdout.trim(), "ready");
  assert.equal(requests.length, 2);
  assert.deepEqual(requests[0], requests[1]);
  const resumed = await ben(...pricing, "--json", "-c", "-p", "two");
  const events = resumed.stdout.trim().split("\n").map(line => JSON.parse(line));
  assert.equal(events.at(-1).type, "answer");
  const { elapsed_ms, ...totals } = events.at(-1).usage;
  assert.ok(elapsed_ms > 0);
  assert.deepEqual(totals, {
    turns: 2, input: 160, output: 24, cached: 80, cost_usd_nanos: 416000, missing: 0, unpriced: 0,
  });
  const summary = (await ben("stats")).stdout;
  assert.match(summary, /2 model calls · 160 in · 24 out/);
  assert.match(summary, /80 tokens \(50%\)/);
  assert.match(summary, /USD 0\.000416/);
  assert.match((await ben("sessions", "--all")).stdout, /project +one/);
});

test("no retry after the start of a streamed response", async t => {
  const delta = 'data: {"choices":[{"index":0,"delta":{"content":"partial"}}]}\n\n';
  const { ben, requests } = await fixture(t, [[503, delta], [200, answer]]);
  await assert.rejects(ben("--json", "-p", "go"), e => e.stdout.includes("partial"));
  assert.equal(requests.length, 1);
});

test("a budget stops tool dispatch, future requests and unmetered calls", async t => {
  const args = JSON.stringify({ path: "blocked", content: "blocked" });
  const call = { id: "c", type: "function", function: { name: "write", arguments: args } };
  const message = { role: "assistant", content: "", tool_calls: [call] };
  const reply = { choices: [{ finish_reason: "tool_calls", message }] };
  const { ben, requests, session, cwd } = await fixture(t, [[200, { ...reply, usage }], [200, reply]]);
  const flags = [...pricing, "--max-cost", ".000208", "--files", "--yes", "-p", "go"];
  await assert.rejects(ben(...flags), /Reached --max-cost/);
  await assert.rejects(ben(...flags, "-c"), /Reached --max-cost/);
  assert.equal(requests.length, 1);
  assert.equal(JSON.parse(readFileSync(join(session(), "transcript.json"))).at(-1).tool_call_id, "c");
  await assert.rejects(ben(...flags, "--no-session"), /missing token counts/);
  assert.equal(requests.length, 2);
  assert.equal(existsSync(join(cwd, "blocked")), false);
});

test("headless edits remain undoable when the transcript changes mid-turn", async t => {
  const { ben, session, cwd } = await fixture(t, [[200, answer], () => {
    const file = join(session(), "transcript.json");
    writeFileSync(file, readFileSync(file, "utf8") + "\n");
    const args = JSON.stringify({ path: "note", content: "updated" });
    const call = { id: "c", type: "function", function: { name: "write", arguments: args } };
    const message = { role: "assistant", content: "", tool_calls: [call] };
    return [200, { choices: [{ finish_reason: "tool_calls", message }], usage }];
  }]);
  writeFileSync(join(cwd, "note"), "original");
  await ben("-p", "begin");
  await assert.rejects(ben("--mode", "auto", "-c", "-p", "change note"), /Transcript changed/);
  assert.equal(readFileSync(join(cwd, "note"), "utf8"), "updated");
  const journal = JSON.parse(readFileSync(join(session(), "edits.json")));
  assert.deepEqual(journal.done[0].files, [{ path: "note", before: "original", after: "updated" }]);
});

test("rejected edits restore the accepted transcript and retain a separate recovery copy", async t => {
  const { ben, requests, session } = await fixture(t, [[200, answer], [422, {}], [200, answer]]);
  await ben("-p", "first");
  const path = join(session(), "transcript.json");
  const original = readFileSync(path, "utf8");
  const edited = original.replace("ready", "modified");
  writeFileSync(path, edited);
  await assert.rejects(ben("-c", "-p", "again"), /Restored the last checkpoint/);
  assert.equal(readFileSync(path, "utf8"), original);
  const backup = readdirSync(session()).find(name => name.startsWith("rejected-"));
  assert.equal(readFileSync(join(session(), backup), "utf8"), edited);
  await ben("-c", "-p", "now");
  assert.equal(requests[1].messages.at(-2).content, "modified");
  assert.equal(requests[2].messages.at(-2).content, "ready");
  assert.equal(requests.length, 3);
});
