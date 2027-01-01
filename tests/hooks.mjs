// Run node --test tests/hooks.mjs after building ./ben.
// Every example in docs/hooks.md runs here as a real hook.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const binary = fileURLToPath(new URL("../ben", import.meta.url));
const guide = readFileSync(new URL("../docs/hooks.md", import.meta.url), "utf8");
const blocks = [...guide.matchAll(/^```(\w+)\n([\s\S]*?)^```$/gm)].map(m => ({ kind: m[1], text: m[2] }));
const config = JSON.parse(blocks.find(b => b.kind === "json" && b.text.includes('"hooks"')).text);
const files = Object.fromEntries(blocks.flatMap(b => {
  const name = b.text.match(/^(?:\/\/|#) ([\w-]+\.(?:js|sh|blood))\n/)?.[1];
  return name ? [[name, b.text]] : [];
}));

function setup(t) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "ben-hooks-")));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "project");
  const bin = join(root, "bin");
  for (const dir of [cwd, bin, join(root, ".ben/hooks")]) mkdirSync(dir, { recursive: true });
  // Stand-ins, so an example never formats, tests or notifies for real.
  for (const [name, body] of [["npx", "exit 1"], ["npm", "echo broken; exit 1"], ["osascript", "exit 0"], ["notify-send", "exit 0"]]) {
    writeFileSync(join(bin, name), `#!/bin/sh\n${body}\n`, { mode: 0o755 });
  }
  const hooks = config.hooks.map(({ project, ...hook }) => hook);
  writeFileSync(join(root, ".ben/hooks.json"), JSON.stringify({ hooks }));
  for (const [name, text] of Object.entries(files)) writeFileSync(join(root, ".ben/hooks", name), text);
  const env = { PATH: `${bin}:${process.env.PATH}`, HOME: root, BEN_HOME: join(root, ".ben"), NO_COLOR: "1" };
  return (name, event) => {
    const args = ["hooks", "test", name, ...(event ? [event] : [])];
    const ran = spawnSync(binary, args, { cwd, env, timeout: 40_000, encoding: "utf8" });
    return ran.stdout + ran.stderr;
  };
}

test("the guide's configuration and files belong together", () => {
  assert.deepEqual(config.hooks.map(h => h.run).sort(), Object.keys(files).sort());
});

test("every example in the hooks guide runs and answers as described", t => {
  const run = setup(t);
  const expected = {
    guard: /"ask": true/, billing: /Ben continues/, format: /"context": "Prettier could not format src\/app.js/,
    tests: /"continue": "The tests fail[\s\S]*broken/, notify: /Ben continues/, context: /"context": "Current branch/,
    "small-model": /"context": "Work in small steps/, "hide-emails": /Ben continues/, "no-keys": /Ben continues/,
    "cheap-agents": /"deny": "Too small a task/, audit: /Ben continues/,
  };
  for (const [name, answer] of Object.entries(expected)) assert.match(run(name), answer, name);
  assert.match(run("notify", "approval_needed"), /exit 0/);
});

test("the Blood example compiles and runs", { skip: spawnSync("blood", ["-V"]).error && "blood is not installed" }, t => {
  assert.match(setup(t)("readonly-docs"), /exit 0[\s\S]*Ben continues/);
});
