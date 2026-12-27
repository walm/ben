// Run with node --test tests/login.mjs after building ./ben. Only the callback uses a socket.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { createHash, generateKeyPairSync, sign } from "node:crypto";
import {
  existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { createInterface } from "node:readline";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const binary = fileURLToPath(new URL("../ben", import.meta.url));
const run = promisify(execFile);
const issuer = "https://auth.openai.com";
const api = "https://api.openai.com/v1";
const tokenURL = issuer + "/api/accounts/oauth/token";
const revokeURL = issuer + "/api/accounts/oauth/revoke";
const client = "oaiapp_offline_fixture";
const scope = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct";
const code = "dummy-sign-in-code";
const email = "test@example.invalid";

function identity(nonce, sub = "offline-account") {
  const { publicKey, privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
  const key = { ...publicKey.export({ format: "jwk" }), alg: "RS256", use: "sig", kid: "fixture" };
  const iat = Math.floor(Date.now() / 1000);
  const claims = { iss: issuer, aud: client, sub, nonce, email, iat, exp: iat + 3600 };
  const input = [{ alg: key.alg, kid: key.kid }, claims]
    .map(value => Buffer.from(JSON.stringify(value)).toString("base64url")).join(".");
  const signature = sign("RSA-SHA256", Buffer.from(input), privateKey).toString("base64url");
  return { jwks: { keys: [key] }, id_token: input + "." + signature };
}

// Installed as a standalone executable in a private PATH, with no system curl fallback.
function mockCurl() {
  const { appendFileSync, readFileSync } = require("node:fs");
  const file = name => __dirname + "/" + name;
  const args = process.argv.slice(2);
  const url = args[args.indexOf("--url") + 1];
  const headers = [];
  let data;
  if (args.includes("--config") && args[args.indexOf("--config") + 1] === "-") {
    for (const line of readFileSync(0, "utf8").split("\n")) {
      const field = /^(header|data-binary)\s*=\s*(.+)$/.exec(line);
      if (!field) continue;
      if (field[1] === "header") headers.push(JSON.parse(field[2]));
      else data = JSON.parse(field[2]);
    }
  }
  const reply = JSON.parse(readFileSync(file("routes.json"), "utf8"))[url];
  const call = { url, args, headers, data };
  if (url.endsWith("/revoke")) {
    const saved = JSON.parse(readFileSync(file(".ben/auth.json"), "utf8"));
    call.beforeRevocation = saved.accounts[0].refresh_token;
  }
  appendFileSync(file("calls.jsonl"), JSON.stringify(call) + "\n");
  if (reply === undefined) throw new Error("Unexpected request to " + url);
  let body = reply;
  if (url.endsWith("/token")) body = reply[new URLSearchParams(data).get("grant_type")];
  if (url.endsWith("/responses")) {
    const input = JSON.parse(data).input;
    const wantsRead = input.at(-1).role === "user" && input.at(-1).content === "Read the note";
    body = wantsRead ? reply.read : reply.answer;
  }
  if (body === undefined) throw new Error("Unexpected payload for " + url);
  const status = body.httpStatus ?? 200;
  if (body.httpStatus) body = body.payload;
  process.stdout.write((typeof body === "string" ? body : JSON.stringify(body)) + "\n" + status);
}

const event = data => "data: " + JSON.stringify(data) + "\n\n";
const completed = item => event({
  type: "response.completed", response: { status: "completed", output: [item] },
});

function routes(nonce, sub, granted = scope) {
  const { jwks, id_token } = identity(nonce, sub);
  const grant = { token_type: "Bearer", expires_in: 3600, scope: granted };
  return {
    [issuer + "/.well-known/openid-configuration"]: {
      issuer, jwks_uri: issuer + "/.well-known/jwks.json", revocation_endpoint: revokeURL,
    },
    [issuer + "/.well-known/jwks.json"]: jwks,
    [tokenURL]: {
      authorization_code: { ...grant, id_token, access_token: "dummy-access", refresh_token: "dummy-refresh" },
      refresh_token: { ...grant, access_token: "rotated-access", refresh_token: "rotated-refresh" },
    },
    [api + "/models"]: { models: [
      { visibility: "hide", slug: "hidden", display_name: "Hidden" },
      { visibility: "list", slug: "first-visible", display_name: "Default" },
      { visibility: "list", slug: "second-visible", display_name: "Other" },
    ] },
    [api + "/responses"]: {
      read: completed({
        type: "function_call", namespace: "ben", name: "read", call_id: "call-read",
        arguments: JSON.stringify({ path: "note.txt" }),
      }),
      answer: event({ type: "response.output_text.delta", delta: "Found it" }) + completed({
        type: "message", role: "assistant", content: [{ type: "output_text", text: "Found it" }],
      }),
    },
    [revokeURL]: "",
  };
}

function fixture(t, extraEnv = {}) {
  const root = mkdtempSync(join(tmpdir(), "ben-login-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "project");
  mkdirSync(cwd);
  writeFileSync(join(cwd, "note.txt"), "file marker 731");
  const openssl = process.env.PATH.split(delimiter).map(dir => join(dir, "openssl")).find(existsSync);
  assert.ok(openssl, "OpenSSL is required to verify the disposable test ID token");
  symlinkSync(openssl, join(root, "openssl"));
  symlinkSync(process.execPath, join(root, "node"));
  writeFileSync(join(root, "curl"), "#!/usr/bin/env node\n(" + mockCurl + ")();\n", { mode: 0o700 });
  const env = { PATH: root, HOME: root, BEN_HOME: join(root, ".ben"), NO_COLOR: "1", ...extraEnv };
  const auth = join(env.BEN_HOME, "auth.json");
  const saved = () => JSON.parse(readFileSync(auth, "utf8"));
  const calls = () => readFileSync(join(root, "calls.jsonl"), "utf8").trim().split("\n").filter(Boolean).map(JSON.parse);
  writeFileSync(join(root, "calls.jsonl"), "");
  const requests = url => calls().filter(call => call.url === url);
  const ben = (...args) => run(binary, args, { cwd, env, timeout: 15000 });
  const respond = replies => writeFileSync(join(root, "routes.json"), JSON.stringify(replies));
  function expire() {
    const expired = saved();
    expired.accounts[0].expires_at = 1;
    writeFileSync(auth, JSON.stringify(expired));
    return expired;
  }

  async function signIn({ sub, granted, denied = false } = {}) {
    const prior = existsSync(auth) && saved();
    const returning = Boolean(prior && prior.accounts.length);
    const login = ben("login", "--no-browser");
    const lines = createInterface({ input: login.child.stderr });
    const printed = new Promise(resolve => lines.on("line", line => {
      if (line.startsWith("https://")) resolve(line);
    }));
    try {
      const url = new URL(await Promise.race([printed, login.then(() => assert.fail("Missing sign-in URL"))]));
      assert.equal(url.origin + url.pathname, issuer + "/api/accounts/authorize");
      const query = Object.fromEntries(url.searchParams);
      assert.equal(query.client_id, returning ? client : "dynamic_agent_client");
      assert.equal(query.agent_name_hint, returning ? undefined : "Ben");
      assert.ok(query.ext_agent_host_id);
      if (prior) assert.equal(query.ext_agent_host_id, prior.host_id);
      assert.equal(query.response_type, "code");
      assert.equal(query.resource, api);
      assert.deepEqual(query.scope.split(" ").sort(), scope.split(" ").sort());
      assert.equal(query.code_challenge_method, "S256");
      assert.ok(query.state && query.nonce && query.state !== query.nonce);
      assert.match(query.redirect_uri, /^http:\/\/127\.0\.0\.1:\d+\/auth\/callback$/);
      const replies = denied ? {} : routes(query.nonce, sub, granted);
      if (!denied) respond(replies);
      async function callback(params, expected) {
        const response = await fetch(query.redirect_uri + "?" + new URLSearchParams(params), {
          redirect: "error", signal: AbortSignal.timeout(3000),
        });
        assert.equal(response.status, expected);
        assert.ok(!(await response.text()).includes(code));
      }
      if (!returning) await callback({ state: "wrong-state", code, client_id: client }, 400);
      const params = denied ? { error: "access_denied" } : { code };
      if (!returning && !denied) params.client_id = client;
      await callback({ ...params, state: query.state }, denied ? 400 : 200);
      return { result: await login, query, replies };
    } finally {
      if (login.child.exitCode === null) login.child.kill();
      await login.catch(() => {});
    }
  }
  return { auth, ben, calls, expire, requests, respond, saved, signIn };
}

test("ChatGPT browser login, plan inference, concurrent refresh and logout", async t => {
  const { auth, ben, calls, expire, requests, saved, signIn } = fixture(t);
  const { result, query, replies } = await signIn();
  assert.equal(requests(tokenURL).length, 1);
  const grant = Object.fromEntries(new URLSearchParams(requests(tokenURL)[0].data));
  assert.equal(grant.grant_type, "authorization_code");
  assert.equal(grant.code, code);
  assert.equal(grant.client_id, client);
  assert.equal(grant.resource, api);
  assert.equal(grant.redirect_uri, query.redirect_uri);
  assert.match(grant.code_verifier, /^[A-Za-z0-9._~-]{43,128}$/);
  assert.equal(createHash("sha256").update(grant.code_verifier).digest("base64url"), query.code_challenge);
  assert.equal(saved().host_id, query.ext_agent_host_id);
  assert.equal(saved().accounts[0].client_id, client);
  assert.equal(statSync(auth).mode & 0o777, 0o600);
  const status = await ben("login", "status");
  assert.ok(status.stdout.includes(email));
  const modelsShown = (await ben("model", "--list")).stdout;
  assert.match(modelsShown, /first-visible.*Default/);
  assert.match(modelsShown, /second-visible.*Other/);
  assert.doesNotMatch(modelsShown, /hidden/);
  assert.match((await ben("model")).stdout, /chatgpt · first-visible/);

  const before = calls().length;
  await assert.rejects(ben("--provider", "chatgpt", "--api-base", "https://example.invalid/v1", "-p", "Try"));
  assert.equal(calls().length, before, "A custom endpoint must never receive plan credentials");
  const answer = await ben("--read-only", "-p", "Read the note");
  assert.equal(answer.stdout.trim(), "Found it");
  const models = requests(api + "/models");
  assert.ok(models.length > 0);
  assert.equal(models[0].data, undefined);
  const turns = requests(api + "/responses");
  assert.equal(turns.length, 2);
  for (const call of [...models, ...turns]) assert.ok(call.headers.includes("Authorization: Bearer dummy-access"));
  const [first, second] = turns.map(call => JSON.parse(call.data));
  for (const body of [first, second]) {
    assert.equal(body.model, "first-visible");
    assert.equal(body.stream, true);
    assert.equal(body.store, false);
  }
  assert.ok(first.tools.some(group => group.name === "ben" && group.tools.some(tool => tool.name === "read")));
  const output = second.input.at(-1);
  assert.equal(output.type, "function_call_output");
  assert.equal(output.call_id, "call-read");
  assert.match(output.output, /file marker 731/);

  expire();
  await Promise.all(["A", "B"].map(text => ben("--no-session", "-p", text)));
  const grants = requests(tokenURL);
  assert.equal(grants.length, 2, "Only one process should redeem the old refresh token");
  assert.deepEqual(Object.fromEntries(new URLSearchParams(grants[1].data)), {
    grant_type: "refresh_token", client_id: client, refresh_token: "dummy-refresh", resource: api,
  });
  const refreshed = requests(api + "/responses").slice(2);
  assert.equal(refreshed.length, 2);
  for (const call of refreshed) assert.ok(call.headers.includes("Authorization: Bearer rotated-access"));

  const logout = await ben("logout");
  const revocations = requests(revokeURL);
  assert.equal(revocations.length, 1);
  assert.equal(revocations[0].beforeRevocation, "rotated-refresh");
  assert.deepEqual(Object.fromEntries(new URLSearchParams(revocations[0].data)), {
    token_type_hint: "refresh_token", token: "rotated-refresh", client_id: client,
  });
  const account = saved().accounts[0];
  assert.equal(account.client_id, client);
  assert.ok(!account.access_token && !account.refresh_token && !account.id_token);
  const after = await ben("login", "status");
  assert.match(after.stdout, /signed out/i);
  const publicText = JSON.stringify([calls().map(call => call.args), result, status, answer, logout, after]);
  for (const secret of [grant.code_verifier, code, replies[tokenURL].authorization_code.id_token,
    "dummy-access", "dummy-refresh", "rotated-access", "rotated-refresh"]) {
    assert.ok(!publicText.includes(secret), "Leaked credential in curl arguments or CLI output");
  }
});

test("returning sign-in keeps the account bound to the verified subject across logout", async t => {
  const { ben, calls, requests, saved, signIn } = fixture(t);
  const initial = await signIn();
  const original = saved();
  const before = calls().length;
  await assert.rejects(signIn({ denied: true }), /declined/i);
  assert.equal(calls().length, before, "Denied sign-in must not exchange a code");
  assert.deepEqual(saved(), original);

  await ben("logout");
  const signedOut = saved();
  // Same email, different verified subject. No token may replace this registration.
  await assert.rejects(signIn({ sub: "another-account" }), /another account/i);
  assert.deepEqual(saved(), signedOut);
  const returning = await signIn();
  for (const field of ["state", "nonce", "code_challenge"]) {
    assert.notEqual(returning.query[field], initial.query[field]);
  }
  assert.equal(returning.query.id_token_hint, undefined);
  const exchange = new URLSearchParams(requests(tokenURL).at(-1).data);
  assert.equal(exchange.get("client_id"), client);
  assert.equal(exchange.get("redirect_uri"), returning.query.redirect_uri);
  assert.equal(saved().accounts.length, 1);
  assert.equal(saved().accounts[0].subject, original.accounts[0].subject);
  assert.match((await ben("login", "status")).stdout, /ChatGPT plan/i);
});

test("identity-only consent blocks model requests until plan permission is granted", async t => {
  const { ben, calls, requests, signIn } = fixture(t, { OPENAI_API_KEY: "unused-test-key" });
  await assert.rejects(signIn({ granted: "openid profile email" }), /plan usage is disabled/i);
  assert.equal(requests(api + "/models").length, 0);
  const before = calls().length;
  await assert.rejects(ben("--provider", "chatgpt", "-p", "Try"), /plan usage is disabled/i);
  assert.equal(calls().length, before);
  const retry = await signIn();
  assert.equal(retry.query.prompt, "consent");
  assert.equal(requests(api + "/models").length, 1);
});

test("transient refresh failure keeps tokens, invalid_grant clears them without API key fallback", async t => {
  const { ben, calls, expire, respond, saved, signIn } = fixture(t, { OPENAI_API_KEY: "unused-test-key" });
  const { replies } = await signIn();
  const expired = expire();
  const before = calls().length;
  const prompt = () => ben("--no-session", "-p", "Try");
  function failRefresh(httpStatus, error) {
    replies[tokenURL].refresh_token = { httpStatus, payload: { error } };
    respond(replies);
  }
  failRefresh(503, "temporarily_unavailable");
  await assert.rejects(prompt(), /503/);
  assert.deepEqual(saved(), expired);
  failRefresh(400, "invalid_grant");
  await assert.rejects(prompt(), /invalid_grant/);
  const account = saved().accounts[0];
  assert.equal(account.client_id, client);
  assert.equal(account.subject, expired.accounts[0].subject);
  assert.ok(!account.access_token && !account.refresh_token && !account.id_token);
  await assert.rejects(prompt(), /signed out/i);
  assert.deepEqual(calls().slice(before).map(call => call.url), [tokenURL, tokenURL]);
});

test("a ChatGPT plan tool call runs code mode and returns only the selected result", async t => {
  const { ben, requests, respond, signIn } = fixture(t);
  const { replies } = await signIn();
  replies[api + "/responses"].read = completed({
    type: "function_call", namespace: "ben", name: "codemode", call_id: "extract",
    arguments: JSON.stringify({ code: 'return (await tools.read({path: "note.txt"})).split(" ").at(-1)' }),
  });
  respond(replies);
  const answer = await ben("--code-mode", "--read-only", "--no-session", "--json", "-p", "Read the note");
  const events = answer.stdout.trim().split("\n").map(JSON.parse);
  assert.deepEqual(events.filter(e => e.type === "tool").map(e => e.name), ["codemode", "code → read"]);
  assert.equal(events.at(-1).type, "answer");
  const turns = requests(api + "/responses");
  assert.equal(turns.length, 2);
  const [first, second] = turns.map(call => JSON.parse(call.data));
  assert.ok(first.tools.some(group => group.name === "ben" && group.tools.some(tool => tool.name === "codemode")));
  assert.deepEqual(second.input.at(-1), { type: "function_call_output", call_id: "extract", output: "731" });
  assert.doesNotMatch(turns[1].data, /file marker/);
});

test("workers stay on the selected account even when a different account is active", async t => {
  const { auth, ben, requests, respond, saved, signIn } = fixture(t);
  const { replies } = await signIn();
  const data = saved();
  data.accounts.push({
    ...data.accounts[0], client_id: "another-client", subject: "another-user", model: "another-model",
    access_token: "another-access", refresh_token: "another-refresh",
  });
  data.active = 2;
  writeFileSync(auth, JSON.stringify(data));
  assert.match((await ben("model")).stdout, /another-model/);
  replies[api + "/responses"].read = completed({
    type: "function_call", namespace: "ben", name: "subagent", call_id: "research",
    arguments: JSON.stringify({ task: "Find the note" }),
  });
  respond(replies);
  const answer = await ben("--account", "1", "--subagents", "--no-session", "-p", "Read the note");
  assert.equal(answer.stdout.trim(), "Found it");
  const calls = requests(api + "/responses");
  assert.equal(calls.length, 3);
  assert.match(JSON.parse(calls[1].data).input.at(-1).content, /Find the note/);
  for (const call of calls) {
    assert.ok(call.headers.includes("Authorization: Bearer dummy-access"));
    assert.equal(JSON.parse(call.data).model, "first-visible");
  }
  assert.equal(saved().active, 2);
});

test("logout retries server errors, reports unconfirmed revocation and clears local tokens", async t => {
  const { ben, requests, respond, saved, signIn } = fixture(t);
  const { replies } = await signIn();
  replies[revokeURL] = { httpStatus: 503, payload: "unavailable" };
  respond(replies);
  await assert.rejects(ben("logout"), /could not confirm revocation/i);
  assert.equal(requests(revokeURL).length, 2);
  assert.ok(!saved().accounts[0].refresh_token);
  assert.equal(saved().accounts[0].client_id, client);
});

test("API keys from stdin select a provider, remain private and can be removed", async t => {
  const { auth, ben, calls, saved } = fixture(t);
  const key = "test-key-not-a-secret";
  const login = ben("login", "anthropic");
  login.child.stdin.end(key + "\n");
  const result = await login;
  assert.ok(!JSON.stringify(result).includes(key));
  assert.ok(!JSON.stringify(await ben("login", "status")).includes(key));
  assert.equal(statSync(auth).mode & 0o777, 0o600);
  assert.equal(saved().keys.anthropic, key);
  assert.match((await ben("model")).stdout, /anthropic/);
  await ben("logout", "anthropic");
  assert.ok(!saved().keys.anthropic);
  assert.equal(calls().length, 0);
});
