# Code mode

Code mode lets a JavaScript function call several tools and filter their output before it reaches the model. For example, a script can scan every file in a directory and return only the three largest filenames and line counts.

Ben embeds [BloodJS](https://github.com/bona-sh/bloodjs/tree/v0.5.1) in the native executable. You can build and run it without Node.js or npm. Write plain JavaScript with `await` and `Promise.all`. Leave out TypeScript annotations and module imports.

## Run a script

Use `ben code` to run a JavaScript function body locally. You can try these examples in the Ben checkout without a provider key. The first finds the pinned compiler version.

```sh
./ben --read-only code 'const file = await tools.read({path: "package.blood"}); return file.split("\n").filter(line => line.includes("toolchain"))'
```

For longer scripts use stdin. This one counts the Blood files in the current directory and reads the first two.

```sh
./ben --read-only code - <<'JS'
const files = (await tools.list({})).split("\n").filter(f => f.endsWith(".blood"));
const [a, b] = await Promise.all(files.slice(0, 2).map(path => tools.read({path})));
text({ files: files.length, firstTwoLengths: [a.length, b.length] });
JS
```

## Use code mode in chat

Code mode is on by default. Start `ben --no-code-mode` or type `/tools disable codemode` to turn it off. To run one yourself, enter `/code` followed by the JavaScript. Try `/code return ALL_TOOLS` to see the available names and descriptions.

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
