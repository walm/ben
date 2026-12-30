# Code mode

Ben can combine tool calls in JavaScript and send just the results back to the model. Code mode is on by default and needs no Node.js installation.

## Run a script

List the directories in your project without contacting a model:

```sh
ben --read-only code 'return (await tools.list({})).split("\n").filter(name => name.endsWith("/"))'
```

For longer scripts, pipe JavaScript into `ben code -`. Use plain JavaScript with `await`, without imports or TypeScript annotations.

## Use code mode in chat

Type `/code` followed by JavaScript. Try `/code return ALL_TOOLS` to see available tools. To turn code mode off, use `/tools disable codemode` or start `ben --no-code-mode`.

- `await tools.read({path})` and the other listed tools resolve to text or throw on error. Nested calls go through Ben's [normal permission checks](tools.md#review-an-action). Ben handles calls one at a time, including those submitted with `Promise.all`.
- Only script output and errors return to the model. Use `text(value)`, `console.log` or `return` to select output.
- Use `store(key, value)` and `load(key)` for small JSON values within the running conversation. State resets on restart or transcript reload. An error discards pending store changes. Completed file and shell operations still take effect.

## Execution limits

Each script runs in a fresh BloodJS VM in a separate Ben process with an empty environment. The script has no direct filesystem, process or network APIs.

| Resource | Limit |
| --- | --- |
| JavaScript source | 256 KiB |
| Nested tool calls | 32 per script |
| Elapsed time | 30 seconds, including tool calls and approval waits |
| VM execution | 50 million steps |
| VM memory | 64 MiB, excluding parsing and host overhead |
| Stored state | 32 KiB |
| Output | 16 KiB |

To lower the time or output limit for one script, put a comment such as `// @options: {"timeout_ms": 5000, "max_output_tokens": 1000}` on its first line. Ben budgets four UTF-8 bytes per output token.

[All guides](README.md)
