// One sandbox per process. Ben owns tool execution and all permission checks.
import { createInterface } from "node:readline";

const maxCalls = 32;
const maxTime = 30_000;
const maxArgs = 64 * 1024;
const maxState = 32 * 1024;
const maxOutput = 16 * 1024;

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = lines[Symbol.asyncIterator]();

async function receive() {
  const { value, done } = await input.next();
  if (done) throw new Error("Missing message from Ben");
  return JSON.parse(value);
}

function send(message) {
  process.stdout.write(JSON.stringify(message) + "\n");
}

function clip(value, limit = maxOutput) {
  const bytes = Buffer.from(value);
  if (bytes.length <= limit) return value.toWellFormed();
  const marker = "\n[truncated]";
  if (limit <= marker.length) return "";
  return bytes.subarray(0, limit - marker.length).toString().replace(/\uFFFD$/, "") + marker;
}

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

async function run({ code, tools, state }) {
  const { CodemodeSandbox, parseCodemodeSource } = await import("@earendil-works/pi-codemode");
  const source = parseCodemodeSource(code);
  const store = JSON.parse(state || "{}");
  if (!isObject(store)) throw new Error("Expected an object for code mode state");

  const controller = new AbortController();
  let calls = 0;
  let queue = Promise.resolve();
  function dispatch(name, args, signal) {
    if (++calls > maxCalls) {
      controller.abort(new Error("Limit of 32 tool calls exceeded"));
      return;
    }
    // Promise.all is valid in a script, but there is only one reply channel.
    const task = queue.then(async () => {
      signal.throwIfAborted();
      if (!isObject(args)) throw new Error("Tool arguments must be an object");
      const payload = JSON.stringify(args);
      if (Buffer.byteLength(payload) > maxArgs) throw new Error("Tool arguments exceed 64 KiB");
      send({ kind: "call", name, arguments: payload });
      const reply = await receive();
      if (typeof reply.ok !== "boolean" || typeof reply.content !== "string") {
        throw new Error("Invalid tool reply");
      }
      if (!reply.ok) throw new Error(reply.content);
      return reply.content;
    });
    queue = task.catch(() => {});
    return task;
  }

  const vm = new CodemodeSandbox({
    timeoutMs: Math.min(maxTime, source.options.timeoutMs ?? maxTime),
    memoryLimitBytes: 64 * 1024 * 1024,
    tools: tools.filter(tool => tool.name !== "codemode").map(({ name, description }) => ({
      name, description,
      execute: (args, { signal }) => dispatch(name, args, signal),
    })),
  });

  try {
    const result = await vm.execute(source.code, { store, signal: controller.signal });
    const output = result.output.map(item => item.type === "text" ? item.text : "[image omitted]");
    if (!result.ok) {
      const error = "Script failed: " + result.error.message;
      return { ok: false, state, content: clip([error, ...output].join("\n")) };
    }
    if (result.value !== undefined) {
      output.push(typeof result.value === "string" ? result.value : JSON.stringify(result.value));
    }
    const next = { ...store, ...result.storeWrites.set };
    for (const key of result.storeWrites.delete) delete next[key];
    const saved = JSON.stringify(next);
    if (Buffer.byteLength(saved) > maxState) throw new Error("Code mode state exceeds 32 KiB");
    const limit = Math.min(maxOutput, (source.options.maxOutputTokens ?? maxOutput) * 4);
    return { ok: true, state: saved, content: clip(output.join("\n"), limit) };
  } finally {
    await vm.close();
  }
}

let state = "";
try {
  const request = await receive();
  if (typeof request.state !== "string" || Buffer.byteLength(request.state) > maxState) {
    throw new Error("Invalid or oversized code mode state");
  }
  state = request.state;
  send({ kind: "done", ...await run(request) });
} catch (error) {
  const content = error.code === "ERR_MODULE_NOT_FOUND"
    ? "Install code mode from Ben's source directory with npm ci --prefix runtime --ignore-scripts"
    : clip(error.message);
  send({ kind: "done", ok: false, content, state });
} finally {
  lines.close();
  process.stdin.destroy();
}
