# Tools and approvals

Ben enables Bash, file tools, [web tools](web.md) and code mode by default. In Ask mode, the model can read workspace files without confirmation, but Bash commands, file changes and new websites require approval. For inspection only, use `ben --read-only`.

## Review an action

Ben shows the command or proposed file contents before asking for approval. A `↪` marks a wrapped line. Edits show removed lines with `-` and added lines with `+`.

- Type **y** and press **Enter** to allow one action.
- In interactive chat, type **a** and press **Enter** to allow all remaining Bash commands and enabled file writes and edits for this prompt, including the action shown. This also applies inside code mode. The grant ends when the turn finishes, fails or stops, before any queued prompt starts. **Shift+Tab** clears the grant and cycles the session mode.
- Press **Enter** with an empty answer to deny it.
- Press **Esc** in chat to stop the turn.

In fullscreen chat, use **PgUp/PgDn** to review long requests. If the window is too small to show a preview, enlarge it before answering. An approval never enables a disabled tool or removes a sandbox or read-only restriction.

Choose an approval mode at startup or press **Shift+Tab** at the prompt or during a turn. The shortcut cycles through Ask, Auto edits and Full. It changes how Ben handles future requests. A pending question still requires your answer.

| Start with | Native writes and edits | Model-requested Bash |
| --- | --- | --- |
| `ben --mode ask` (default) | Ask for each change | Ask |
| `ben --mode auto` | Allow workspace file changes automatically | Ask |
| `ben --mode full` or `ben -y` | Allow automatically | Allow automatically |
| `ben --read-only` | Disabled | Disabled |

Auto edits enables Ben’s file tools for this chat. If you switch during a turn, newly enabled tools become available on the next prompt. You can turn them off with `/tools disable files`. Full pre-approves the enabled tools. For a fresh chat with both file edits and Bash pre-approved, use `ben --mode full`.

The same rules apply to [code mode](code-mode.md). Read-only sessions stay locked. Inspection skills temporarily lock the mode for the duration of the task. Approval modes are never saved in settings.

**By default an approved Bash command has your account’s filesystem and network access.** Bash receives a small allowlist of shell variables. The write sandbox still permits reads and network access. Use Full only with tasks and projects you trust. Without a terminal, Ben denies requests that still require your approval.

## Choose a tool set

| Option | Effect |
| --- | --- |
| `--no-files` | Disable file tools and code mode. Auto mode still enables file edits and read-only mode still allows inspection. |
| `--no-code-mode` | Disable JavaScript without changing file access. |
| `--files` | Enable `list`, `read`, literal `search`, `write` and exact-match `edit`. |
| `--read-only` | Allow file inspection while disabling shell and file mutations, even with `--yes`. |
| `--code-mode` | Enable [code mode](code-mode.md) and the file tools allowed by the current policy. |
| `-y`, `--yes` | Same as `--mode full` for this invocation. |
| `--sandbox` | Restrict Bash writes to the workspace with macOS sandbox-exec or Linux bubblewrap. |
| `--worktree` | Start in a detached Git worktree at HEAD. |
| `ben hooks` | Run [your own code](hooks.md) on Ben's events, in JavaScript, shell or Blood. |
| `--pre-bash-hook PATH` | Let a trusted executable veto shell commands. |
| `ben web`, `--no-web` | Choose how Ben [searches the web and reads pages](web.md), or start without it. |
| `--subagents` | Delegate focused questions to separate read-only workers. |
| `ben agents` | Name [subagents that use other models](isolation.md#ask-other-models). |
| `--worker-writes` | Opt into automatic file edits in a separate worktree for each first-level worker. |
| `--trust` | Include project instructions, skills and enabled project plugins for this invocation. |

Read operations run without confirmation and can send workspace text to the provider. File tools reject absolute paths, parent traversal, symbolic links, special files and selected sensitive paths such as `.git`, `.ben`, `auth.json` and `.env`. These checks do not provide OS isolation.

File tools handle UTF-8 files up to 1 MiB. Read offsets start at line 1. Search skips common dependency and build directories. Foreground Bash stops after 60 seconds or 1 MiB of output. Results sent to the model are limited to about 32 KiB per tool.

## Secrets

Ben replaces secrets it knows with their name, such as `[secret:DB_PASSWORD]`, before text reaches a provider, your saved chats or your input history. This covers tool results, your prompts and project instructions. Your screen can still show the real value while a command runs.

Ben knows the values of variables named like a key, token, secret or password, and of URLs with a password. It looks in its own environment and in `.env` files in the current folder. It also knows your saved provider keys and sign-ins.

- **Ben can't recognize a key it doesn't know**, such as one written directly in a source file. A [hook](hooks.md#examples) can look for patterns.
- It skips values shorter than 10 characters, plain words, numbers and paths. Encoded or split values get through.
- Ben refuses to write a placeholder to a file or use it in a command, so it can't overwrite the real value.
- Bash never receives your API key variables. It gets a short list, such as `PATH` and `HOME`.

To turn this off, set `"show_secrets": true` in `~/.ben/settings.json`.

## Background tools

In fullscreen chat, ask Ben to run a command in the background, or press **Ctrl+B** while it runs. The usual Bash permissions apply. Background tasks have no time limit. Press **Ctrl+T** to [view or stop tasks](terminal.md#background-commands).

Ben gets a completion notice for tasks it starts and can request their logs. Retrieved output goes to your provider and may be saved in the transcript. Commands you start with `/bg` stay local.

## Save tool preferences

Run `ben tools` to check active tools. If you see no file tools, run `ben tools enable codemode` to restore file tools and code mode. Disabling `files` also disables `codemode`. Enabling `codemode` enables `files`. Use the names `files`, `codemode` and `subagent` to change the defaults. In a running chat, `/tools` changes apply to that chat unless you append `--save`.

```sh
ben tools enable codemode
ben tools enable subagent
ben tools disable subagent
ben --no-config tools
```

## Instructions and skills

Run `ben prompt` to inspect the effective prompt. Replace the base with `~/.ben/prompt.md`, `--system-prompt-file FILE`, `--system-prompt TEXT` or `/prompt TEXT` in chat. Use `--append-system-prompt TEXT` to add instructions. In chat, try `/prompt show`, `/prompt set TEXT`, `/prompt append TEXT`, `/prompt file PATH` and `/prompt reset`.

When you [trust a project](isolation.md#project-trust), Ben also reads `AGENTS.md` from the current directory. Built-in `/design`, `/plan` and `/review` tasks use read-only tools. `/build` uses the active permissions.

Add a skill in `~/.ben/skills/NAME/SKILL.md` or a trusted project's `.ben/skills/NAME/SKILL.md`. Use lowercase letters, digits, hyphens and underscores for names, up to 64 characters. Run `ben skills` to see available names, then invoke a skill with `/NAME task` or `$NAME task`. [Plugins](integrations.md#plugins) can also supply skills and prompt text.

[All guides](README.md)
