// Run with node --test tests/hosted.mjs after building ./ben. A fake curl answers every request.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));
const run = promisify(execFile);
const auth = "https://auth.x.ai/oauth2/";
const chat = "https://api.x.ai/v1/chat/completions";
const models = "https://api.x.ai/v1/models";
const go = "https://opencode.ai/inference/go/openai/v1/chat/completions";
const zen = "https://opencode.ai/inference/openai/v1/chat/completions";

// Each URL has a queue of [status, body]. The last reply repeats.
function mockCurl() {
  const { appendFileSync, readFileSync, renameSync, writeFileSync } = require("node:fs");
  const file = name => __dirname + "/" + name;
  const args = process.argv.slice(2);
  const url = args[args.indexOf("--url") + 1];
  const call = { url, args, headers: [] };
  for (const line of readFileSync(0, "utf8").split("\n")) {
    const field = /^(header|data-binary|user-agent)\s*=\s*(.+)$/.exec(line);
    if (!field) continue;
    if (field[1] === "header") call.headers.push(JSON.parse(field[2]));
    else call[field[1]] = JSON.parse(field[2]);
  }
  appendFileSync(file("calls.jsonl"), JSON.stringify(call) + "\n");
  const routes = JSON.parse(readFileSync(file("routes.json"), "utf8"));
  const queue = routes[url];
  if (!queue) throw new Error("Unexpected request to " + url);
  const [status, body] = queue[0];
  if (queue.length > 1) {
    // Parallel runs read this file. Replace it in one step.
    queue.shift();
    writeFileSync(file("routes." + process.pid), JSON.stringify(routes));
    renameSync(file("routes." + process.pid), file("routes.json"));
  }
  process.stdout.write((typeof body === "string" ? body : JSON.stringify(body)) + "\n" + status);
}

function fixture(t, extra = {}) {
  const root = mkdtempSync(join(tmpdir(), "ben-hosted-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "project");
  mkdirSync(cwd);
  symlinkSync(process.execPath, join(root, "node"));
  writeFileSync(join(root, "curl"), "#!/usr/bin/env node\n(" + mockCurl + ")();\n", { mode: 0o700 });
  const env = { PATH: root, HOME: root, BEN_HOME: join(root, ".ben"), NO_COLOR: "1", ...extra };
  const path = join(env.BEN_HOME, "auth.json");
  const calls = url => readFileSync(join(root, "calls.jsonl"), "utf8").trim().split("\n").filter(Boolean)
    .map(JSON.parse).filter(call => !url || call.url === url);
  writeFileSync(join(root, "calls.jsonl"), "");
  const ben = (...args) => run(binary, args, { cwd, env, timeout: 20000 });
  async function fails(...args) {
    const error = await ben(...args).then(() => assert.fail("Expected a failure"), error => error);
    return error.stdout + error.stderr;
  }
  return {
    path, calls, ben, fails, env,
    saved: () => JSON.parse(readFileSync(path, "utf8")),
    save: data => writeFileSync(path, JSON.stringify(data), { mode: 0o600 }),
    route: replies => writeFileSync(join(root, "routes.json"), JSON.stringify(replies)),
  };
}

const device = {
  device_code: "device-secret", user_code: "ABCD-1234", expires_in: 60, interval: 1,
  verification_uri: "https://accounts.x.ai/oauth2/device",
  verification_uri_complete: "https://accounts.x.ai/oauth2/device?user_code=ABCD-1234",
};
const grant = { token_type: "Bearer", access_token: "access-1", refresh_token: "refresh-1", expires_in: 3600 };
const answer = text => ({
  choices: [{ index: 0, finish_reason: "stop", message: { role: "assistant", content: text } }],
  usage: { prompt_tokens: 5, completion_tokens: 2 },
});
const form = call => Object.fromEntries(new URLSearchParams(call["data-binary"]));
const header = (call, name) => call.headers.find(line => line.toLowerCase().startsWith(name + ": "))?.slice(name.length + 2);

test("Grok device login, inference, rotating refresh and logout", async t => {
  const { path, calls, ben, fails, saved, save, route } = fixture(t, { XAI_API_KEY: "unrelated-key" });
  route({
    [auth + "device/code"]: [[200, device]],
    [auth + "token"]: [[400, { error: "authorization_pending" }], [200, grant]],
  });
  const login = await ben("login", "grok", "--no-browser");
  assert.match(login.stderr, /accounts\.x\.ai\/oauth2\/device\?user_code=ABCD-1234/);
  assert.match(login.stdout, /Signed in with Grok/);
  assert.doesNotMatch(login.stdout + login.stderr, /device-secret|access-1|refresh-1/);
  assert.equal(statSync(path).mode & 0o777, 0o600);
  const start = calls(auth + "device/code")[0];
  assert.equal(form(start).referrer, "ben");
  assert.match(start["user-agent"], /^ben\/\d/);
  assert.equal(form(calls(auth + "token")[1]).device_code, "device-secret");
  assert.match((await ben("model")).stdout, /grok · grok-4\.7/);
  assert.match((await ben("login", "status")).stdout, /grok · signed in/);
  assert.match((await ben("doctor").catch(error => error)).stdout, /Grok signed in/);

  route({ [chat]: [[200, answer("Hello")]] });
  assert.equal((await ben("-p", "Hi")).stdout.trim(), "Hello");
  await ben("-c", "-p", "Again");
  const turns = calls(chat);
  assert.equal(turns.length, 2);
  // The subscription is used even when an API key is also set.
  for (const call of turns) assert.equal(header(call, "authorization"), "Bearer access-1");
  assert.match(header(turns[0], "x-grok-conv-id"), /^ben-\d+$/);
  assert.equal(header(turns[0], "x-grok-conv-id"), header(turns[1], "x-grok-conv-id"));
  for (const call of calls()) assert.doesNotMatch(call.args.join(" "), /access-1|refresh-1|device-secret/);

  const before = calls().length;
  assert.match(await fails("--api-base", "https://example.invalid/v1", "-p", "Hi"), /cannot be used with --api-base/);
  assert.equal(calls().length, before, "A custom endpoint must never receive the subscription token");

  const expire = () => { const data = saved(); data.grok.expires_at = 1; save(data); };
  expire();
  route({
    [chat]: [[200, answer("Fresh")]],
    [auth + "token"]: [[200, { ...grant, access_token: "access-2", refresh_token: "refresh-2" }], [400, { error: "invalid_grant" }]],
  });
  const refreshes = calls(auth + "token").length;
  // Refresh tokens are single use, so parallel runs must share one refresh.
  await Promise.all([1, 2, 3].map(() => ben("--no-session", "-p", "Hi")));
  assert.equal(calls(auth + "token").length, refreshes + 1);
  assert.equal(form(calls(auth + "token").at(-1)).refresh_token, "refresh-1");
  assert.equal(saved().grok.refresh_token, "refresh-2");

  route({ [auth + "revoke"]: [[200, ""]] });
  assert.match((await ben("logout", "grok")).stdout, /Signed out of Grok/);
  assert.equal(form(calls(auth + "revoke")[0]).token, "refresh-2");
  assert.equal(saved().grok, undefined);
  assert.match(await fails("-p", "Hi"), /ben login grok/);
});

test("shell commands cannot read the new provider keys", async t => {
  const { ben, calls, route, env } = fixture(t, { XAI_API_KEY: "xai-key", OPENCODE_API_KEY: "open-key" });
  env.PATH += ":/bin:/usr/bin";
  const command = 'echo "[$XAI_API_KEY$OPENCODE_API_KEY]"';
  const call = { id: "call-1", type: "function", function: { name: "bash", arguments: JSON.stringify({ command }) } };
  route({ [chat]: [
    [200, { choices: [{ finish_reason: "tool_calls", message: { role: "assistant", content: null, tool_calls: [call] } }] }],
    [200, answer("Done")],
  ] });
  assert.equal((await ben("--provider", "xai", "--yes", "-p", "Check")).stdout.trim(), "Done");
  assert.equal(JSON.parse(calls(chat)[1]["data-binary"]).messages.at(-1).content.trim(), "[]");
});

test("Grok failures explain what to do and never save a partial session", async t => {
  const { path, calls, ben, fails, saved, save, route, env } = fixture(t);
  route({ [auth + "device/code"]: [[200, device]], [auth + "token"]: [[400, { error: "access_denied" }]] });
  assert.match(await fails("login", "grok", "--no-browser"), /declined/);
  route({ [auth + "device/code"]: [[403, { error: "unauthorized_client" }]] });
  assert.match(await fails("login", "grok", "--no-browser"), /unauthorized_client.*ben login xai/);
  route({ [auth + "device/code"]: [[200, { ...device, verification_uri_complete: "https://example.invalid/x" }]] });
  const refused = await fails("login", "grok", "--no-browser");
  assert.match(refused, /Unexpected Grok sign-in/);
  assert.doesNotMatch(refused, /example\.invalid/);
  assert.throws(() => statSync(path));

  mkdirSync(env.BEN_HOME, { recursive: true, mode: 0o700 });
  const session = { access_token: "a", refresh_token: "r", expires_at: 4e9 };
  save({ active: 0, host_id: "", accounts: [], keys: {}, grok: session });
  route({ [chat]: [[403, { code: "permission-denied", error: "Not allowed" }]] });
  assert.match(await fails("--provider", "grok", "-p", "Hi"), /HTTP 403 · Not allowed.*may not allow this plan.*ben login xai/);
  assert.equal(calls(chat).length, 1);
  save({ active: 0, host_id: "", accounts: [], keys: {}, grok: { ...session, expires_at: 1 } });
  route({ [auth + "token"]: [[400, { error: "invalid_grant" }]] });
  assert.match(await fails("--provider", "grok", "-p", "Hi"), /session expired.*ben login grok/);
  assert.equal(saved().grok, undefined);
});

test("model lists hide unusable models and keep keys on their own host", async t => {
  const { calls, ben, route, saved } = fixture(t, { XAI_API_KEY: "xai-key", OPENCODE_API_KEY: "open-key" });
  route({
    [models]: [[200, { data: [{ id: "grok-4.7" }, { id: "grok-imagine-image" }] }]],
    "https://opencode.ai/inference/v1/models": [[200, { data: [
      { id: "glm-5.3", type: "chat", limit: { context: 1000000 } }, { id: "big-pickle", type: "chat" },
    ] }]],
    "https://opencode.ai/inference/go/v1/models": [[200, { data: [{ id: "kimi-k3", type: "chat" }] }]],
    [chat]: [[200, answer("xai")]], [go]: [[200, answer("go")]], [zen]: [[200, answer("zen")]],
  });
  assert.equal((await ben("--provider", "xai", "model", "--list")).stdout.trim(), "grok-4.7");
  assert.equal((await ben("--provider", "opencode", "model", "--list")).stdout.trim(), "glm-5.3");
  assert.equal((await ben("--provider", "opencode-go", "model", "--list")).stdout.trim(), "kimi-k3");
  assert.equal(saved().windows["opencode:glm-5.3"], 1000000);
  assert.equal(header(calls(models)[0], "authorization"), "Bearer xai-key");
  for (const call of calls().filter(call => call.url.includes("opencode.ai"))) assert.equal(call.headers.some(line => /authorization/i.test(line)), false);

  for (const [provider, url, key] of [["xai", chat, "xai-key"], ["opencode", zen, "open-key"], ["opencode-go", go, "open-key"]]) {
    assert.equal((await ben("--provider", provider, "-p", "Hi")).stdout.trim(), provider.replace("opencode-", "").replace("opencode", "zen"));
    const call = calls(url)[0];
    assert.equal(header(call, "authorization"), "Bearer " + key);
    assert.match(call["user-agent"], /^ben\/\d/);
    assert.match(header(call, provider === "xai" ? "x-grok-conv-id" : "x-opencode-session"), /^ben-\d+$/);
  }
});
