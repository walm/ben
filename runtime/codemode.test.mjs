import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { test } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const bridge = fileURLToPath(new URL("codemode.mjs", import.meta.url));
const tools = [{ name: "read", description: "Read a file" }];
const line = message => JSON.stringify(message) + "\n";

function run(code, state = "", replies = []) {
  const child = spawnSync(process.execPath, [bridge], {
    input: [{ code, tools, state }, ...replies].map(line).join(""),
    encoding: "utf8",
    timeout: 5000,
  });
  assert.equal(child.status, 0, child.stderr || String(child.error));
  const events = child.stdout.trim().split("\n").map(row => JSON.parse(row));
  const done = events.pop();
  assert.equal(done.kind, "done");
  assert.ok(events.every(event => event.kind === "call"));
  return { ...done, events };
}

test("a single reply channel handles Promise.all and keeps nested output private", async t => {
  const child = spawn(process.execPath, [bridge], { timeout: 5000 });
  t.after(() => child.kill());
  const closed = once(child, "close");
  const events = [];
  const lines = createInterface({ input: child.stdout });
  lines.on("line", row => events.push(JSON.parse(row)));
  child.stdin.write(line({
    code: 'const data = await Promise.all(["a", "b"].map(path => tools.read({path}))); text(data[0].length); return data[1]',
    tools, state: "",
  }));
  await once(lines, "line");
  await delay(25);
  assert.deepEqual(events, [{ kind: "call", name: "read", arguments: '{"path":"a"}' }]);
  child.stdin.write(line({ ok: true, content: "private" }));
  await once(lines, "line");
  assert.deepEqual(events[1], { kind: "call", name: "read", arguments: '{"path":"b"}' });
  child.stdin.write(line({ ok: true, content: "two" }));
  assert.deepEqual(await closed, [0, null]);
  assert.deepEqual(events.slice(2), [{ kind: "done", ok: true, state: "{}", content: "7\ntwo" }]);
});

test("model code has no Node APIs and receives only declared tools", () => {
  const result = run("return [typeof process, typeof fetch, typeof require, ALL_TOOLS.map(t => t.name)]");
  assert.deepEqual(JSON.parse(result.content), ["undefined", "undefined", "undefined", ["read"]]);
});

test("only successful scripts commit store writes", () => {
  const saved = run('store("n", 4); console.log("saved")');
  assert.equal(saved.content, "saved");
  const failed = run('store("n", 5); await tools.read({path:"x"})', saved.state, [{ ok: false, content: "Denied" }]);
  assert.equal(failed.ok, false);
  assert.match(failed.content, /Denied/);
  assert.equal(failed.state, saved.state);
  const loaded = run('const n = load("n"); store("n", undefined); return n', failed.state);
  assert.equal(loaded.content, "4");
  assert.deepEqual(JSON.parse(loaded.state), {});
});

test("state, output and argument sizes are bounded", () => {
  const large = run('store("x", "x".repeat(32768))');
  assert.equal(large.ok, false);
  assert.equal(large.state, "");
  const clipped = run('return "🚁".repeat(5000)');
  assert.ok(Buffer.byteLength(clipped.content) <= 16384);
  assert.match(clipped.content, /truncated/);
  const args = run('await tools.read({path: "x".repeat(65536)})');
  assert.equal(args.ok, false);
  assert.deepEqual(args.events, []);
});

test("the 33rd call never reaches Ben", () => {
  const result = run("for (let i = 0; i < 33; i++) await tools.read({i})", "",
    Array(32).fill({ ok: true, content: "" }));
  assert.equal(result.ok, false);
  assert.match(result.content, /32 tool calls/);
  assert.equal(result.events.length, 32);
});

test("the VM terminates runaway scripts", () => {
  const result = run('// @options: {"timeout_ms": 100}\nwhile(true) {}');
  assert.equal(result.ok, false);
  assert.match(result.content, /timed out/);
});
