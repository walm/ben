# Tools and approvals

Ben enables Bash, file tools and code mode by default. In Ask mode, the model can read workspace files without confirmation, but Bash commands and file changes require approval. For inspection only, use `ben --read-only`.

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
| `--pre-bash-hook PATH` | Let a trusted executable veto shell commands. |
| `--subagents` | Delegate focused questions to separate read-only workers. |
| `--worker-writes` | Opt into automatic file edits in a separate worktree for each first-level worker. |
| `--trust` | Include project instructions, skills and enabled project plugins for this invocation. |

Read operations run without confirmation and can send workspace text to the provider. File tools reject absolute paths, parent traversal, symbolic links, special files and selected sensitive paths such as `.git`, `.ben`, `auth.json` and `.env`. These checks do not provide OS isolation.

File tools handle UTF-8 files up to 1 MiB. Read offsets start at line 1. Search skips common dependency and build directories. Foreground Bash stops after 60 seconds or 1 MiB of output. Results sent to the model are limited to about 32 KiB per tool.

## Background tools

In fullscreen chat, the agent can request `bash` with `background` set to `true`. The usual Bash permissions, pre-execution hook, environment and sandbox apply. Ben starts an independent process group with no time limit. You can [follow and stop it in Tasks](terminal.md#background-commands).

You can also press **Ctrl+B** while Bash runs in the foreground. The command keeps its original start time and output, and the foreground time and output limits end. The hook runs only once. The waiting caller receives a task ID in place of the final Bash result, so a code mode script may continue before its command finishes.

Ben automatically notifies the agent of the exit status of its tasks. Several completions can share one notification. The notification does not include the command output, your draft or queued images. It starts a fresh turn, so a previous **A + Enter** grant has expired. To avoid a loop, the agent cannot request new background tasks during a notification turn. You can still move a running command with **Ctrl+B** yourself.

The agent can call `task_output` with an integer `id` to read the latest 8 KiB of a running job or the last 1 MiB captured from a finished job. Each read returns up to 32,000 bytes. Use `offset` and `limit` to page through the text. A partial response includes the next byte offset. The tool only serves agent-started jobs retained in the current chat’s Tasks list. Retrieved text becomes part of the provider conversation and can be saved in the transcript.

By default the coordinator can make 20 model calls per task. Set `--max-turns N` to change this. See [Trust and execution](isolation.md) for project trust, worktree review, worker depth and parallelism.

## Save tool preferences

Run `ben tools` to check active tools. Disabling `files` also disables `codemode`. Enabling `codemode` enables `files`. Use the names `files`, `codemode` and `subagent` to change the defaults. In a running chat, `/tools` changes apply to that chat unless you append `--save`.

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
