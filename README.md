# Ben

Ben is a terminal coding agent written in [Blood](https://blood-lang.org/). Start a conversation in a project, send a task from a pipe, or give the model a small JavaScript environment to combine tool calls and filter their output.

Ben ships as a single native executable, including the [BloodJS](https://github.com/bona-sh/bloodjs) JavaScript engine for code mode. You can build, install and run Ben without Node.js or npm.

## Install or build

From an unpacked native release for your platform, run `./install.sh`. This places Ben in `~/.local/bin`. Choose a different location with an absolute `PREFIX`. The same installer works from a checkout containing a built `ben` binary. Code mode is included automatically.

### Build from source

Install [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24) and Clang 16 or newer. Use macOS on Apple silicon or a supported Linux host with Bash and curl on `PATH`. ChatGPT sign-in also needs the `openssl` command for ID token verification. The package pins the Blood version. The first build uses Git to fetch the BloodJS revision in `package.lock`.

```sh
blood pkg fetch
blood build -o ben
./ben --help
./ben tools
```

Sign in with an eligible ChatGPT Plus or Pro account, or [configure an API key](#api-keys). Try the first task in read-only mode.

```sh
./ben login
./ben doctor
./ben --read-only -p "Where does this project handle permissions?"
./ben --files --code-mode --subagents
```

To use this checkout from another directory, add it to your current shell's path with `export PATH="$PWD:$PATH"`. Run `ben` in the project you want to work on. The working directory determines the workspace and the session list.

## Sign in with ChatGPT

Run `ben login` and finish authorization in your browser. Choose your account and allow Ben to use your ChatGPT plan. Ben saves `chatgpt` as the default provider and selects the first visible model in your account's catalog. Check the selection with `ben model`. Use `ben model --list` to see the available names, then `ben model NAME` to save a different one.

```sh
ben login --no-browser   # print the link and wait for the local browser callback
ben login status         # list accounts and key sources offline
ben login --new-account  # register another account on this machine
ben login --account 2    # reauthorize account 2 and make it active
ben --account 1 -p "Explain the last change"  # one run with account 1
ben logout               # revoke and sign out of the active ChatGPT session
ben logout --account 2   # sign out of a specific account
```

Sign-in uses [OpenAI's public client flow](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) with PKCE and a temporary callback on `127.0.0.1`. Open the link on the same machine within five minutes. Ben verifies the signed identity and checks the granted permissions. If plan access is disabled, run `ben login` again to grant it. Availability depends on your account and workspace. Review [usage and connected apps](https://chatgpt.com/settings/usage) in ChatGPT.

Ben refreshes tokens automatically. A chat and its research workers keep the selected account even if you sign in elsewhere. Requests use the [Responses API](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) with `store: false`. Plan requests never fall back to API keys or use custom endpoints. To use an API key for a particular request, select its provider explicitly.

Credentials are stored in plaintext in `~/.ben/auth.json` with owner-only permissions (`0600`). Keep `BEN_HOME` outside shared and version-controlled directories. Signing out clears access, refresh and ID tokens. Ben retains the host ID, registration and account label for future sign-ins. If Ben cannot confirm revocation, disconnect it in ChatGPT Settings.

### API keys

Run `ben login openai`, `ben login anthropic`, `ben login gemini` or `ben login openrouter` to save a key and select that provider. Paste the key at the hidden prompt or pipe it from a secret manager through stdin. Use `ben logout openai` or the corresponding provider name to remove the saved key. Provider environment variables override saved keys.

| Provider | API key environment variable | Default model |
| --- | --- | --- |
| `openai` (initial default) | `OPENAI_API_KEY` | `gpt-4.1` |
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-sonnet-4-6` |
| `gemini` | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` |
| `openrouter` | `OPENROUTER_API_KEY` | `openai/gpt-4.1` |

`ben doctor` checks the current setup offline. Flags (`--provider`, `-m`) override environment variables (`BEN_PROVIDER`, `BEN_MODEL`), which override saved settings. Use `ben --provider anthropic model claude-sonnet-4-6` to save a provider and model together. `--no-config` skips saved preferences and still allows credential lookup.

For a compatible server, pass `--api-base` or set `BEN_API_BASE` to the root including the version prefix. Use a tool-capable model. Custom endpoints use only `BEN_API_KEY`, which can be unset for a local server. Use HTTPS for remote endpoints.

```sh
ben --provider openai --api-base http://127.0.0.1:8080/v1 -m local-model --read-only -p "List the entry points"
```

Ben uses curl for transport. It sends credentials and request bodies over stdin. The OpenAI and OpenRouter adapters use [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). Gemini uses the [OpenAI-compatible endpoint](https://ai.google.dev/gemini-api/docs/openai). Anthropic uses [Messages](https://platform.claude.com/docs/en/api/messages/create).

## Tools and approval

| Option | Effect |
| --- | --- |
| Default | The model gets `bash`. Ben asks before each command. |
| `--files` | Add `list`, `read`, literal `search`, `write` and exact-match `edit`. |
| `--read-only` | Remove shell and file mutations, even with `--yes`. |
| `--sandbox` | Restrict Bash writes to the workspace with macOS sandbox-exec or Linux bubblewrap. |
| `--worktree` | Start in a detached Git worktree at HEAD. |
| `--pre-bash-hook PATH` | Let a trusted executable veto shell commands. |
| `--worker-writes` | Opt into automatic file edits in a separate worktree for each first-level worker. |
| `--subagents` | Let the coordinator delegate focused questions to fresh read-only workers. |
| `--code-mode` | Add `codemode` and the file tools allowed by the current policy. |
| `--trust` | Include project instructions, skills and enabled project plugins for this invocation. |
| `--yes` | Pre-approve shell commands and file mutations for this invocation. |

Ben shows the command or proposed file contents before asking for approval. A `↪` marks a wrapped line. Edits show removed lines with `-` and added lines with `+`. Type **y** and press **Enter** to allow one action. Press **Enter** with an empty answer to deny it. In chat, **Esc** stops the turn.

Read operations run without confirmation and can send workspace text to the provider. File tools reject absolute paths, parent traversal, symbolic links, special files and selected sensitive paths such as `.git`, `.ben`, `auth.json` and `.env`. These checks do not provide OS isolation. **By default an approved Bash command has your account’s filesystem and network access.** The write sandbox still permits reads and network access. Its environment contains a small allowlist of shell variables. Use `--yes` only with tasks and projects you trust. Without a terminal, writes and shell calls are denied unless you specify `--yes`.

Independent reads and worker assignments run in batches of two by default. Change the batch size with `--parallelism 1` through `--parallelism 4`. Coordinator writes run serially. Each worker receives its assignment in a separate process with up to five model calls. The coordinator receives its conclusion. Ben allows four workers per user task and defaults to 20 coordinator calls, adjustable with `--max-turns`.

File tools handle UTF-8 files up to 1 MiB. Read offsets start at line 1. Search skips common dependency and build directories. Bash stops after 60 seconds or 1 MiB of output. Results sent to the model are limited to about 32 KiB per tool.

```sh
ben tools enable codemode
ben tools enable subagent
ben tools disable subagent
ben --no-config tools
```

Use `files`, `codemode` and `subagent` as the saved tool names. Automatic approval applies to one run. Use `ben trust` and `ben untrust` to control remembered project trust. See [trust, execution and delegation](docs/isolation.md) for worker depth, per-worktree review and the limits of each permission mode.

## Code mode

Use `ben code` to run a JavaScript function body locally. It supports `await` and `Promise.all`. Write plain JavaScript without TypeScript annotations or module imports. This example runs from the Ben checkout without a provider key.

```sh
./ben --read-only code 'const file = await tools.read({path: "package.blood"}); return file.split("\n").filter(line => line.includes("toolchain"))'
```

For longer scripts use stdin.

```sh
./ben --read-only code - <<'JS'
const files = (await tools.list({})).split("\n").filter(f => f.endsWith(".blood"));
const [a, b] = await Promise.all(files.slice(0, 2).map(path => tools.read({path})));
text({ files: files.length, firstTwoLengths: [a.length, b.length] });
JS
```

Start `ben --code-mode` to let a model run scripts. For example, ask it to find the three largest modules and return only filenames and line counts. In chat, `/code return ALL_TOOLS` runs a script directly.

- Each script runs in a fresh BloodJS VM in a separate Ben process with an empty environment. The script has no direct filesystem, process or network APIs.
- `await tools.read({path})` and the other listed tools resolve to text or throw on error. Nested calls go through Blood's normal permission checks. Ben handles calls one at a time, including those submitted with `Promise.all`.
- Only script output and errors return to the model. Use `text(value)`, `console.log` or `return` to select output. Use `store(key, value)` and `load(key)` for small JSON values within the running conversation. State resets on restart or transcript reload.
- Limits are 32 nested calls, 30 seconds of elapsed time, 50 million VM steps, 64 MiB of VM memory, 32 KiB of state and 16 KiB of output. Waiting for a tool or approval counts toward the deadline. The VM memory budget excludes parsing and host overhead. An error discards pending store changes. Completed file and shell operations still take effect.

To lower the time or output limit for one script, put a comment such as `// @options: {"timeout_ms": 5000, "max_output_tokens": 1000}` on its first line. Ben budgets four UTF-8 bytes per output token.

## Conversations and automation

```sh
ben                                  # interactive chat
ben sessions                         # saved chats in this directory
ben sessions --all                   # include other projects
ben stats                            # aggregate recorded usage
ben --image screenshot.png -p "What is wrong with this layout?"
ben -c                               # continue the latest
ben resume SESSION_ID                # reopen by ID
ben run "Explain the latest change"  # same as -p
git diff | ben --no-session --read-only -p -
ben --read-only --json -p "/review inspect the parser"
```

### Using the terminal

Type `/` at the start of a prompt to browse commands and available skills. Keep typing to filter. Use **↑** and **↓** to select a match, **Tab** to fill it in and **Enter** to submit. Enter after moving the selection also fills the draft so you can review it first. **Esc** hides the menu and restores history navigation. Try `/t enable c` followed by Tab to complete `/t enable codemode`.

Type **`@`** at the start of a word to search project files, including in a follow-up while Ben works. Try `Review @rdme` to find `README.md`. Matching ignores case and finds letters in order anywhere in the path. Use **↑** and **↓** to choose, then **Tab** or **Enter** to insert the path. **Esc** closes the picker and keeps what you typed. You can add several references before sending, such as `Compare @src/api.ts with @"docs/API notes.md"`.

Only the selected paths go into your prompt. Ben can inspect the files through its enabled tools under the usual permissions. The picker scans once per draft, up to 20,000 files or about 4 MiB of paths. It skips protected paths, symlinks and common build and dependency directories. In Git projects it lists tracked files and untracked files that Git allows. Outside Git it recognizes common `.gitignore` patterns.

| Shortcut | Command | What it does |
| --- | --- | --- |
| `/h` | `/help` | Browse commands by task, with aliases, argument syntax and keyboard shortcuts |
| `/m` | `/model` | Show the model, list choices with `/m --list`, or switch with `/m 2` or `/m provider:model` |
| `/e` | `/effort` | Select `low`, `medium`, `high` or `default` for compatible models |
| `/view` | `/image` | Queue an image from a local path, or clear attachments with `/image clear` |
| `/t` | `/tools` | Show tools or change them for this chat |
| `/s` | `/stats` | Show the latest request and cumulative session usage, including worker calls |
| `/q` | `/quit` | Exit Ben |

Press **Shift+Tab** at the prompt or while Ben works to switch between **ask before changes** and **auto-approve**, even if you started with `--yes`. The new mode applies to future requests until you switch again or exit Ben. Any question already on screen still needs your answer. Read-only sessions and read-only skills stay locked.

The status bar starts with the current approval mode, with **auto-approve** in red. The model or current activity follows. On narrow terminals the approval mode takes priority over optional metrics.

Below the prompt, **ctx** shows the last completed model request’s input and output tokens combined. **tok/s** is the number of output tokens divided by the request duration, including time to first token and excluding local tool execution. A dash means no measurement is available. Set `NO_COLOR=1` to turn off color or `TERM=dumb` to use a plain prompt with the approval mode in the startup banner.

- **Ctrl+G** opens the current draft in your editor, including a follow-up while Ben works. Save and exit (in Vim, `:wq`) to return to the prompt. Press Enter in Ben when ready to send. Exit without saving (`:q!` in Vim) to keep the original draft. Approval prompts ignore this shortcut.
- **At the prompt**, use Alt+Enter to insert a newline, or Shift+Enter when your terminal sends a distinct key sequence. Paste multiline text directly. Ctrl+W deletes a word, Ctrl+U clears to the left, Ctrl+C clears the draft and Ctrl+D exits.
- **While Ben works**, type a follow-up and press Enter to queue it. Up to 16 prompts run in order. Slash and shell commands stay in the draft until you submit them at the idle prompt. Tool approvals have their own input. Esc or Ctrl+C stops the current turn and drops queued prompts. Completed changes stay on disk.
- **To read earlier output**, use PgUp/PgDn or Shift+↑/↓ during a turn. Esc returns from the scrollback view. Use `/verbose` to toggle future tool argument and result previews. `/clear` clears the terminal view. `/new` starts a fresh conversation.
- **To manage the session**, use `/login`, `/login status`, `/logout`, `/sessions` and `/resume`. Resume displays prior prompts and replies. The `!command` shortcut runs your own local command.

Append `--save` to `/model`, `/effort`, `/tools`, `/sandbox`, `/verbose` or `/prompt` to update your defaults. For example, `/effort medium --save`. The numbered picker lists the current model or signed-in ChatGPT catalog and provider defaults. It accepts explicit model IDs too. Changing providers sends existing conversation content to the selected provider on the next request. Start with `/new` to keep that content separate.

### Choosing an editor

Ben uses `$EDITOR`, then `$VISUAL`, then `vim` or `vi`. Choose an editor that waits until you close the file. For example, run `EDITOR=nvim ./ben` or `EDITOR="code --wait" ./ben`. Quoted arguments are supported. Ben passes a private temporary Markdown file to the editor and removes it on return. A failed edit leaves the draft intact.

### Context and spending

Use `/context` to see the active instructions, transcript and last measured context. Ben shows percentages and warns at 80% and 95% if your ChatGPT catalog supplies a window or you set `--context-window N`. Use `ben model --list` to refresh an existing plan’s metadata. Add `--input-price` and `--output-price` in USD per million tokens to estimate costs. `--max-cost` checks the session budget between requests and disables delegation. One request can exceed the estimate. See [usage, retries and recovery](docs/reliability.md).

### Images

Use `/image path/to/screenshot.png` before your question or repeat `--image PATH` on the command line. Choose a model that accepts the supplied format. Ben accepts up to four PNG, JPEG, GIF or WebP images totaling 4 MiB per message. It stores a snapshot with the message and sends it with subsequent history. Use `--no-session` for sensitive images. The overall request size limit still applies.

### Markdown in chat

Ben formats model replies and conversation previews automatically in an interactive terminal. Headings, emphasis, links, lists, checkboxes, quotes and pipe tables use a terminal layout. Fenced code keeps its indentation and literal Markdown. A `diff` fence highlights added and removed lines. Link destinations stay visible.

The renderer works line by line. Opening words of plain prose can appear immediately. Tables wait for the rows so Ben can size the columns. `NO_COLOR=1` keeps the layout without colors or text styles. Use `TERM=dumb` for plain chat. Shell and local script output stay literal. Saved transcripts, redirected output, `-p` and `--json` keep the model's Markdown source.

### Automation and history

Headless runs print the answer to stdout and tool activity to stderr. `--json` emits newline-delimited objects with a `type`, `content`, and optional tool `name`. Types include `delta`, `progress`, `tool`, `result`, `answer` and `error`. A successful run ends with the full `answer` and session `usage` counters. Use `--no-stream` for buffered output. ChatGPT plan requests still stream over HTTP and Ben waits for the completion event before running any tools.

Ben saves completed rounds as editable JSON under `~/.ben/sessions/`. Use `/transcript` to get the exact path. Edit the array between tasks, keeping tool calls and their results paired in order. Ben checks edits before the next task and never replays saved calls. The transcript contains prompts, answers and tool results in plaintext. For ChatGPT it can also include encrypted reasoning items for replay. Rich chat saves up to 100 recent inputs per project in `history.json` for the arrow keys. Use `--no-session` to skip conversation and input storage or set `BEN_HOME` to an absolute directory to relocate settings and history.

## Instructions and extensions

Run `ben prompt` to inspect the effective prompt. Replace the base with `~/.ben/prompt.md`, `--system-prompt-file FILE`, `--system-prompt TEXT` or `/prompt TEXT` in chat. Use `--append-system-prompt` to add instructions. In chat, try `/prompt show`, `/prompt set TEXT`, `/prompt append TEXT`, `/prompt file PATH` and `/prompt reset`. With `--trust`, Ben also reads `AGENTS.md` from the current directory.

Built-in `/design`, `/plan` and `/review` tasks use read-only tools. `/build` uses the active permissions. Add a skill in `~/.ben/skills/NAME/SKILL.md` or a trusted project's `.ben/skills/NAME/SKILL.md`, then invoke it with `/NAME task` or `$NAME task`. Names use lowercase letters, digits, hyphens and underscores.

A plugin can bundle prompt text and skills. Place a `plugin.json` in `~/.ben/plugins/NAME/` or a trusted project's `.ben/plugins/NAME/`.

```json
{
  "enabled": true,
  "description": "Review conventions",
  "prompt": "prompt.md",
  "skills_dir": "skills"
}
```

Paths are relative to the plugin folder. Set `enabled` to false to disable a plugin. Trusted project plugins override same-named user plugins. Use `ben plugins` and `ben skills` to inspect discovery. Use `ben plugins init NAME`, `info NAME`, `enable NAME` or `disable NAME` to manage plugins. Plugins may also supply MCP server definitions.

### External tools and editors

Add an MCP server from the terminal, then request its current tools.

```sh
ben mcp add --transport http spara https://spara.page/mcp
ben mcp servers
ben mcp tools spara
```

In an open chat, use `/mcp reload` or `/mcp refresh` to check the configuration without connecting to any servers. Type `/mcp tools ` and press Tab to complete a server name. Ben picks up changes on the next prompt. Use `ben mcp remove spara` to remove the entry.

Launch `ben acp` from an ACP-compatible editor for text prompts, streaming, tool approvals and cancellation. The [integration guide](docs/integrations.md) covers local stdio servers, bearer tokens and tool calls.

## Development

```sh
blood check
blood lint
blood test --release
blood build -o ben
python3 tests/codemode.py
python3 tests/terminal.py
python3 tests/live.py
python3 tests/external_editor.py
python3 tests/mentions.py
python3 tests/mcp.py
./scripts/package.sh               # native release and checksum in dist/
```

The optional provider and protocol integration suite uses Node.js as its test runner. Run it with `node --test tests/*.mjs`. The integration tests use temporary workspaces, synthetic credentials and loopback sockets. They cover browser callbacks, signed identities, concurrent refresh, revocation, three provider protocols, streaming, permissions, code mode, workers and session recovery. The Python standard-library suite runs the compiled binary in a pseudo-terminal and checks keyboard input, resizing and status updates against a simulated model. Tests never require a live account.

## Credits

[Neo](https://neoharness.dev/) inspired Ben's minimal Bash-first interface, optional workers and editable conversations. [Pi](https://github.com/earendil-works/pi/tree/main/packages/codemode) inspired the code mode interface. The embedded engine is [BloodJS](https://github.com/bona-sh/bloodjs/tree/v0.5.1) ([MIT license](docs/LICENSE.bloodjs)).
