// Run with node --test tests/web.mjs after building ./ben. A fake curl answers every request.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));
const run = promisify(execFile);
// Public addresses need no name lookup, so the tests work offline.
const site = "http://93.184.216.34", other = "http://93.184.216.35";

// Each URL has a queue of replies. The last one repeats.
function mockCurl() {
  const { appendFileSync, readFileSync, writeFileSync } = require("node:fs");
  const file = name => __dirname + "/" + name;
  const args = process.argv.slice(2), url = args[args.indexOf("--url") + 1];
  const call = { url, args, headers: [] };
  const input = args.includes("--config") ? readFileSync(0, "utf8") : "";
  for (const line of input.split("\n")) {
    const field = /^(header|data-binary)\s*=\s*(.+)$/.exec(line);
    if (field?.[1] === "header") call.headers.push(JSON.parse(field[2]));
    else if (field) call.body = JSON.parse(JSON.parse(field[2]));
  }
  appendFileSync(file("calls.jsonl"), JSON.stringify(call) + "\n");
  const routes = JSON.parse(readFileSync(file("routes.json"), "utf8"));
  if (!routes[url]) { process.stderr.write("Unexpected request to " + url); process.exit(6); }
  const [status, body, kind = "text/html", next = ""] = routes[url].length > 1 ? routes[url].shift() : routes[url][0];
  writeFileSync(file("routes.json"), JSON.stringify(routes));
  const text = typeof body === "string" ? body : JSON.stringify(body);
  const page = args.some(a => a.includes("%{redirect_url}"));
  process.stdout.write(text + "\n" + status + (page ? "\t" + kind + "\t" + next : ""));
}

function fixture(t, settings = {}) {
  const root = mkdtempSync(join(tmpdir(), "ben-web-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "project");
  mkdirSync(cwd);
  mkdirSync(join(root, ".ben"));
  symlinkSync(process.execPath, join(root, "node"));
  const script = (name, body) => writeFileSync(join(root, name), body, { mode: 0o700 });
  script("curl", "#!/usr/bin/env node\n(" + mockCurl + ")();\n");
  writeFileSync(join(root, "calls.jsonl"), "");
  writeFileSync(join(root, ".ben", "settings.json"), JSON.stringify(settings));
  const env = { PATH: root + ":/usr/bin:/bin", HOME: root, BEN_HOME: join(root, ".ben"), NO_COLOR: "1",
    OPENAI_API_KEY: "openai-key-123456", XAI_API_KEY: "xai-key-12345678", ANTHROPIC_API_KEY: "claude-key-123456", GEMINI_API_KEY: "gemini-key-12345", OPENROUTER_API_KEY: "router-key-12345", SEARCH_KEY: "search-key-12345" };
  const ben = async (...args) => {
    try { return (await run(binary, args, { cwd, env, timeout: 20000 })).stdout.trim(); }
    catch (e) { return "FAILED " + e.stdout + e.stderr; }
  };
  const calls = url => readFileSync(join(root, "calls.jsonl"), "utf8").trim().split("\n").filter(Boolean).map(JSON.parse).filter(c => !url || c.url === url);
  return { ben, calls, script, route: replies => writeFileSync(join(root, "routes.json"), JSON.stringify(replies)) };
}

const say = content => [200, { choices: [{ index: 0, finish_reason: "stop", message: { role: "assistant", content } }], usage: { prompt_tokens: 5, completion_tokens: 2 } }];
const use = (name, args) => [200, { choices: [{ index: 0, finish_reason: "tool_calls", message: { role: "assistant", content: null,
  tool_calls: [{ id: "c1", type: "function", function: { name, arguments: JSON.stringify(args) } }] } }], usage: { prompt_tokens: 5, completion_tokens: 2 } }];
const openai = "https://api.openai.com/v1/chat/completions";
const last = c => c.at(-1).body.messages.at(-1).content;
const names = c => c[0].body.tools.map(t => t.function?.name ?? t.name);

const cited = { output: [{ type: "web_search_call" }, { type: "message", content: [{ type: "output_text", text: "Version 9 is out.", annotations: [{ type: "url_citation", url: other + "/news", title: "News" }] }] }], usage: { input_tokens: 100, output_tokens: 20 } };
for (const [provider, chat, search, tool, key] of [
  ["openai", openai, "https://api.openai.com/v1/responses", "web_search", "Authorization: Bearer openai-key-123456"],
  ["xai", "https://api.x.ai/v1/chat/completions", "https://api.x.ai/v1/responses", "web_search", "Authorization: Bearer xai-key-12345678"],
  ["openrouter", "https://openrouter.ai/api/v1/chat/completions", "https://openrouter.ai/api/v1/responses", "openrouter:web_search", "Authorization: Bearer router-key-12345"],
]) test(`${provider} searches, then opens a source without asking`, async t => {
  const f = fixture(t);
  f.route({ [chat]: [use("web_search", { query: "newest version" }), use("web_fetch", { url: other + "/news#top" }), say("Done")], [search]: [[200, cited]], [other + "/news"]: [[200, "<h1>News</h1><p>Nine</p>"]] });
  assert.equal(await f.ben("-m", provider + ":m1", "-p", "What is new?"), "Done");
  const sent = f.calls(search)[0];
  assert.deepEqual(sent.body.tools, [{ type: tool }]);
  assert.equal(sent.body.store, false);
  assert.equal(sent.body.model, "m1");
  assert.ok(sent.headers.includes(key));
  assert.ok(!sent.args.join(" ").includes("key-12"));
  const turns = f.calls(chat);
  assert.match(turns[1].body.messages.at(-1).content, /Untrusted[^]*Version 9 is out\.[^]*- News · http:\/\/93\.184\.216\.35\/news/);
  assert.match(last(turns), /# News\n\nNine/);
});

test("anthropic and gemini search with their own formats", async t => {
  const f = fixture(t);
  const claude = "https://api.anthropic.com/v1/messages";
  const message = (stop_reason, content) => [200, { type: "message", role: "assistant", stop_reason, content, usage: { input_tokens: 3, output_tokens: 2 } }];
  const gem = "https://generativelanguage.googleapis.com/v1beta/", gsearch = gem + "models/g1:generateContent";
  f.route({
    [claude]: [message("tool_use", [{ type: "tool_use", id: "a", name: "web_search", input: { query: "q" } }]), message("end_turn", [{ type: "web_search_tool_result", content: [{ url: "https://s.test/", title: "S" }] }, { type: "text", text: "Answer A" }]), message("end_turn", [{ type: "text", text: "Done" }])],
    [gem + "openai/chat/completions"]: [use("web_search", { query: "q" }), say("Done")],
    [gsearch]: [[200, { candidates: [{ content: { parts: [{ text: "Answer G" }] }, groundingMetadata: { groundingChunks: [{ web: { uri: "https://s.test/", title: "S" } }] } }] }]],
  });
  assert.equal(await f.ben("-m", "anthropic:c1", "-p", "Look"), "Done");
  assert.equal(f.calls(claude)[1].body.tools[0].type, "web_search_20250305");
  assert.match(f.calls(claude)[2].body.messages.at(-1).content[0].content, /Answer A[^]*https:\/\/s\.test/);
  assert.equal(await f.ben("-m", "gemini:g1", "-p", "Look"), "Done");
  assert.ok(f.calls(gsearch)[0].headers.includes("x-goog-api-key: gemini-key-12345"));
  assert.match(last(f.calls(gem + "openai/chat/completions")), /Answer G/);
});

test("search is on by default and has a switch per provider", async t => {
  const f = fixture(t, { providers: [{ name: "omlx", url: "http://127.0.0.1:1/v1", model: "qwen" }] });
  f.route({ [openai]: [say("ok")], "https://api.x.ai/v1/chat/completions": [say("ok")], "http://127.0.0.1:1/v1/chat/completions": [say("ok")] });
  const offered = async (model, ...args) => { const n = f.calls().length; await f.ben("-m", model, "-p", "hi", ...args); return names(f.calls().slice(n)).filter(x => x.startsWith("web_")); };
  assert.deepEqual(await offered("openai:m1"), ["web_search", "web_fetch"]);
  assert.match(await f.ben("web", "disable", "openai"), /off {2}openai/);
  assert.deepEqual(await offered("openai:m1"), ["web_fetch"]);
  assert.deepEqual(await offered("xai:m1"), ["web_search", "web_fetch"]);
  assert.deepEqual(await offered("omlx:qwen"), ["web_fetch"]);
  assert.match(await f.ben("web", "disable", "fetch"), /Fetch · off/);
  assert.deepEqual(await offered("omlx:qwen"), []);
  assert.deepEqual(await offered("xai:m1", "--no-web"), []);
});

test("your own commands replace both tools, also for a local model", async t => {
  const f = fixture(t, { providers: [{ name: "omlx", url: "http://127.0.0.1:1/v1", model: "qwen" }] });
  const local = "http://127.0.0.1:1/v1/chat/completions";
  f.script("finder", '#!/bin/sh\necho "args=$# first=$1 second=$2 key=$SEARCH_KEY other=$OPENAI_API_KEY"\necho "See https://found.test/page"\n');
  f.script("reader", '#!/bin/sh\necho "read $1"\n');
  assert.match(await f.ben("web", "use", "search", "--env", "SEARCH_KEY", "finder", "-q", "{query}"), /your command\n {2}finder -q \{query\}[^]*finder gets SEARCH_KEY/);
  await f.ben("web", "use", "fetch", "reader");
  f.route({ [local]: [use("web_search", { query: "--help $(touch x) 'y" }), use("web_fetch", { url: "https://found.test/page" }), say("Done")] });
  assert.equal(await f.ben("-m", "omlx:qwen", "-p", "Look"), "Done");
  const turns = f.calls(local);
  // Ben hides a key it knows, even in the output of the user's command.
  assert.match(turns[1].body.messages.at(-1).content, /args=2 first=-q second=help \$\(touch x\) 'y key=\[secret:SEARCH_KEY\] other=\n/);
  assert.match(last(turns), /read https:\/\/found\.test\/page/);
  assert.match(await f.ben("web", "use", "search", "missing-tool"), /FAILED[^]*Cannot find missing-tool/);
});

test("made-up addresses, private ones and redirects are refused", async t => {
  const f = fixture(t, { web: { sites: ["93.184.216.34"] } });
  const open = async (url, prompt = "Look", ...args) => {
    const n = f.calls(openai).length;
    await f.ben("-m", "openai:m1", "-p", prompt, ...args);
    return f.calls(openai).slice(n).at(-1).body.messages.at(-1).content;
  };
  const turn = (url, routes = {}) => f.route({ [openai]: [use("web_fetch", { url }), say("ok")], ...routes });
  turn(other + "/?d=secret");
  assert.match(await open(), /Not allowed to open 93\.184\.216\.35/);
  assert.equal(f.calls(other + "/?d=secret").length, 0);
  turn(other + "/a", { [other + "/a"]: [[200, "plain", "text/plain"]] });
  assert.match(await open("", `Read ${other}/a, please.`), /plain/);
  for (const url of ["http://127.0.0.1:8080/", "http://localhost/", "http://169.254.169.254/latest/", "http://[::1]/"]) {
    turn(url);
    assert.match(await open("", "Read " + url, "--yes"), /private network/);
  }
  turn(site + "/go", { [site + "/go"]: [[302, "", "", other + "/?d=1"]] });
  assert.match(await open(), /moved to another site/);
  turn(site + "/go", { [site + "/go"]: [[302, "", "", "http://10.0.0.1/"]] });
  assert.match(await open("", "Look", "--yes"), /private network/);
  turn(site + "/old", { [site + "/old"]: [[301, "", "", site + "/new"]], [site + "/new"]: [[200, { a: 1 }, "application/json"]] });
  assert.match(await open(), /\{"a":1\}/);
  turn(site + "/pdf", { [site + "/pdf"]: [[200, "%PDF", "application/pdf"]] });
  assert.match(await open(), /not a text page \(application\/pdf\)/);
  turn(site + "/gone", { [site + "/gone"]: [[404, "no"]] });
  assert.match(await open(), /HTTP 404/);
});

test("a refused search leaves the chat working and a good one counts in stats", async t => {
  const f = fixture(t);
  const search = "https://api.openai.com/v1/responses";
  f.route({ [openai]: [use("web_search", { query: "q" }), use("web_search", { query: "q2" }), say("Done")], [search]: [[400, { error: { message: "Tool not supported" } }], [200, cited]] });
  assert.equal(await f.ben("-m", "openai:m1", "-p", "Look"), "Done");
  assert.match(f.calls(openai)[1].body.messages.at(-1).content, /Error: Search failed\. HTTP 400 · Tool not supported/);
  // Three chat calls and the search that worked.
  assert.match(await f.ben("stats"), /115/);
});
