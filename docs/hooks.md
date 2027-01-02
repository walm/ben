# Hooks

Hooks run your own code when something happens in Ben. Use them to block a command, format a file after an edit, send Ben back to work until the tests pass, or get a notification when it finishes.

A hook can be **JavaScript**, a **shell script**, **Blood** or any other program. It receives one JSON event on standard input and can answer with one JSON object on standard output.

## Your first hook

```sh
ben hooks add before_tool guard.js --tool bash
```

This adds the hook to `~/.ben/hooks.json` and creates `~/.ben/hooks/guard.js`. Replace its contents with this.

```js
// guard.js
export default (e) => {
  const command = e.tool.arguments.command
  if (/git push.*--force/.test(command)) return { deny: "Force pushes are not allowed here." }
  if (/\brm\s+-rf?\b/.test(command)) return { ask: true }
}
```

Try it on sample input, then start a chat.

```sh
ben hooks test guard
ben hooks
```

`deny` stops the command and tells the model why. `ask` shows the approval question, even in Full mode. If the hook returns nothing, Ben continues as usual. Changes to your hooks apply from the next prompt.

## Choose when a hook runs

Each hook in `~/.ben/hooks.json` names one or more events and the file to run. Every other field is a filter or a setting.

```json
{
  "hooks": [
    { "on": "before_tool", "run": "guard.js", "tool": "bash" },
    { "on": "before_tool", "run": "billing.js", "provider": "grok,xai", "tool": "read,write,edit,bash" },
    { "on": "after_edit", "run": "format.sh", "files": "*.js,*.ts", "project": "~/src/shop" },
    { "on": "turn_end", "run": "tests.sh", "project": "~/src/shop", "timeout": 120 },
    { "on": "turn_end,approval_needed", "run": "notify.sh" },
    { "on": "session_start", "run": "context.sh" },
    { "on": "before_model", "run": "small-model.js", "provider": "omlx" },
    { "on": "after_tool", "run": "hide-emails.js" },
    { "on": "prompt_submit", "run": "no-keys.js" },
    { "on": "agent_start", "run": "cheap-agents.js", "model": "claude-opus-*" },
    { "on": "before_tool,after_tool,agent_end", "run": "audit.sh" },
    { "on": "before_tool", "run": "readonly-docs.blood", "tool": "write,edit", "timeout": 30 }
  ]
}
```

| Field | Meaning |
| --- | --- |
| `on` | One [event](#events), or several separated by commas. |
| `run` | A file in `~/.ben/hooks/`, or a path starting with `/` or `~/`. |
| `name` | A name for lists and messages. Defaults to the file name without its ending. |
| `provider`, `model` | Run only for these, such as `grok` or `claude-*`. |
| `tool` | `bash`, `read`, `list`, `search`, `write`, `edit`, `web_search`, `web_fetch`, `codemode` or `task_output`. A tool from an [editor's MCP server](acp.md#your-own-tools-mcp) is `mcp_SERVER_TOOL`. |
| `files` | Run only when the tool has a path that matches, such as `*.ts` or `src/*`. |
| `agent` | Run only for `main`, which is the chat itself, or these [named agents](isolation.md#ask-other-models). Unnamed ones are called `subagent`. |
| `project` | Run only in this project. Worktrees count as the same project. |
| `timeout` | Seconds before Ben stops the hook, from 1 to 600. The default is 10. |
| `env` | Names of environment variables the hook may read. |

Filters accept several values separated by commas. `*` matches any text, and `!` excludes, so `"provider": "!omlx"` means every provider except `omlx`. All filters of a hook must match. Ben does not start the hook otherwise. An empty filter matches everything.

`ben hooks add` takes the same fields as options, and `--here` limits the hook to the current project. In chat, use `/hooks` instead of `ben hooks`. `ben hooks --help` lists every command, option and event.

```sh
ben hooks add after_edit format.sh --files "*.ts" --here
ben hooks disable guard --here
ben hooks enable guard --here
ben hooks remove guard
```

## Events

| Event | Runs | Can answer with |
| --- | --- | --- |
| `session_start` | When a chat or `-p` task starts, and after `/new` or `/resume` | `context` |
| `prompt_submit` | Before your prompt is sent, including messages you send while Ben works | `deny`, `prompt`, `context` |
| `before_model` | Before each request to the model | `deny`, `context` |
| `before_tool` | Before a tool runs and before Ben asks for approval | `deny`, `ask`, `arguments` |
| `after_tool` | When a tool has finished | `result`, `context` |
| `after_edit` | After a successful `write` or `edit`, before `after_tool` | `context` |
| `turn_end` | When Ben has finished answering | `continue` |
| `agent_start` | Before a subagent starts on its task | `deny`, `prompt`, `context` |
| `agent_end` | When a subagent has finished | `continue` |
| `approval_needed` | When Ben asks for your approval | |
| `session_end` | When a chat or `-p` task ends | |

| Answer | Effect |
| --- | --- |
| `deny: "reason"` | Stop here. The model sees the reason for a denied tool. You see it for the others. |
| `ask: true` | Ask for approval, whatever the approval mode is. Without a terminal this denies. |
| `arguments: {…}` | Replace the tool's arguments. You approve the new version. |
| `prompt: "text"` | Replace the prompt or the subagent's task. |
| `result: "text"` | Replace what the model sees as the tool's result. |
| `context: "text"` | Add text for the model. |
| `continue: "text"` | Send Ben back to work with this message, up to three times per turn. |

Hooks run in the order they are listed. Each one sees the changes the previous one made, and the first `deny` ends the chain.

## Input

```json
{
  "event": "before_tool",
  "hook": "guard",
  "provider": "grok",
  "model": "grok-4.7",
  "effort": "high",
  "mode": "ask",
  "agent": "main",
  "source": "chat",
  "session": "1798635462917621000-61263",
  "cwd": "/Users/you/src/shop",
  "project": "/Users/you/src/shop",
  "branch": "main",
  "ben_version": "0.9.0",
  "usage": { "turns": 3, "input": 5200, "output": 340 },
  "tool": { "name": "bash", "arguments": { "command": "npm test" } }
}
```

- `mode` is `ask`, `auto`, `full` or `read-only`, as it was when the turn started.
- `agent` is `main` for the chat itself.
- `source` is `chat`, `run` for `-p`, `acp` for an editor or app, `notification` when a background task woke Ben, or `agent`.
- `usage` covers the session so far.
- `tool` is present for tool events. It has `path` for file tools, and `result`, `ok` and `elapsed_ms` in `after_tool`. `manual` is true for commands you typed with `!` or `/bg`.
- `prompt` is present in `prompt_submit` and `agent_start`.
- `answer`, `ok`, `error`, `files` and `attempt` are present in `turn_end` and `agent_end`. `files` lists what the file tools changed. `attempt` starts at 1 and counts up each time a hook sends Ben back.
- `reason` says why a session starts or ends, and whether `before_model` is for a `turn` or a `compaction`.

The event holds the actual text, before Ben [hides secrets](tools.md#secrets) from the model. Ben does not add its own credentials, and your API key variables are left out of the hook's environment.

## Languages

**JavaScript** (`.js`, `.mjs`) runs inside Ben, so there is nothing to install. Export one function, which may be `async`. It has no access to files, the network, other programs or Node modules, which makes it the safest choice for rules. `console.log` output shows up in `ben hooks test`.

**Shell scripts and programs** run in the current folder with your account's access, outside the Bash sandbox. A `.sh` file works as it is. Make other files executable with `chmod +x`. They get the same limited environment as Bash, such as `PATH` and `HOME`. Name anything else they need in `env`.

Scripts don't have to print JSON. **Exit with status 2** and print a message to standard error. Ben uses the message as the `deny` reason, as `context` after a tool or an edit, or as the `continue` message at the end of a turn. In `session_start`, `prompt_submit` and `agent_start`, plain text on standard output becomes context.

**Blood** (`.blood`) gives you typed events. It needs `blood` on your `PATH`. The first run after a change takes a second or more to compile, so give it a longer `timeout`.

## Examples

These match the configuration above.

### Keep part of a project away from one provider

```js
// billing.js
export default (e) => {
  const target = e.tool.path ?? e.tool.arguments.command ?? ""
  if (target.includes("billing/")) return { deny: `Billing code stays off ${e.provider}. Ask the user to switch models.` }
}
```

This catches direct references. A command such as `cat *` can still reach those files, so use a separate folder for code that must never leave your machine.

### Format files after an edit

```sh
# format.sh
file=$(sed -n 's/.*"path":"\([^"]*\)".*/\1/p')
npx --no-install prettier --write "$file" >/dev/null 2>&1 && exit 0
echo "Prettier could not format $file. Check its syntax." >&2
exit 2
```

Ben tells the model when a hook changes a file, and `/undo` still restores the file as it was before the edit.

### Keep working until the tests pass

```sh
# tests.sh
grep -q '"files":\[' || exit 0
if output=$(npm test 2>&1); then exit 0; fi
echo "The tests fail. Fix the cause, not the tests." >&2
echo "$output" | tail -n 40 >&2
exit 2
```

The first line skips turns that changed no files.

### Get a notification

```sh
# notify.sh
case $(cat) in
  *'"event":"approval_needed"'*) text="Ben needs your approval" ;;
  *) text="Ben is done" ;;
esac
if command -v osascript >/dev/null; then
  osascript -e "display notification \"$text\" with title \"Ben\""
elif command -v notify-send >/dev/null; then
  notify-send Ben "$text"
fi
exit 0
```

On Linux, add `"env": ["DBUS_SESSION_BUS_ADDRESS", "DISPLAY"]` to this hook.

### Start each chat with some context

```sh
# context.sh
cat > /dev/null
echo "Current branch and recent commits"
git log --oneline --decorate -5 2>/dev/null
git status --short 2>/dev/null | head -20
exit 0
```

### Give a local model extra instructions

```js
// small-model.js
export default (e) => ({
  context: "Work in small steps. Read a file before you edit it. Use one tool at a time."
})
```

### Hide personal data from the model

```js
// hide-emails.js
export default ({ tool }) => {
  const clean = tool.result.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[email]")
  if (clean !== tool.result) return { result: clean }
}
```

### Refuse prompts that contain a key

```js
// no-keys.js
export default (e) => {
  if (/\b(sk|ghp|xoxb)[-_][A-Za-z0-9_-]{16,}/.test(e.prompt)) {
    return { deny: "That looks like an API key. Remove it and send the prompt again." }
  }
}
```

### Limit what an expensive agent may do

```js
// cheap-agents.js
export default (e) => {
  if (e.prompt.length < 40) return { deny: "Too small a task for this model. Do it yourself." }
  return { context: "Answer in at most 20 lines." }
}
```

### Log everything

```sh
# audit.sh
cat >> "$HOME/.ben/audit.jsonl"
exit 0
```

Each line is one event. The log contains tool results, so treat it like a transcript.

### Protect files with Blood

```blood
// readonly-docs.blood
@derive(std.Json)
struct Tool { name: str, path: str = "" }

@derive(std.Json)
struct Event { agent: str, tool: Tool }

@derive(std.Json)
struct Answer { deny: str }

fn main() needs { std.sys.Stdio } fails { std.sys.IoError, std.json.Bad } {
    let raw = std.sys.Stdio.read_all_bytes(16_777_216)?
    let e = std.json.decode_bytes<Event>(raw.view_of())?
    if e.tool.path.starts_with("docs/") && e.agent != "main" {
        let answer = Answer { deny: "Only the main chat may change ${e.tool.path}." }
        std.sys.Stdio.write_out(std.json.encode(answer))?
    }
}
```

## Share hooks with a project

Put the same files in the repository to give everyone on the team the same hooks.

```text
.ben/hooks.json
.ben/hooks/check.js
.ben/hooks/test.sh
```

A project's hooks can run code on your computer, so they are off until you allow them. `ben trust`, or `/trust` in chat, shows what they are and asks.

```text
This project has 2 hooks that can run code on your computer.

  check on before_tool
    .ben/hooks/check.js · JavaScript, no file or network access

  test on turn_end
    .ben/hooks/test.sh · runs with your account's access

Do you trust this project?
  y      Yes, and allow its hooks
  n      Yes, but keep its hooks off
  v      View the hook files first
  Enter  Cancel
```

- Ben remembers a fingerprint of `hooks.json` and everything in `.ben/hooks`. **If any of it changes, the hooks turn off until you answer again.** A `git pull` can't add a hook behind your back.
- The fingerprint covers only those files. If a hook runs `npm test`, a change to the npm scripts does not ask again.
- A project can't change or turn off your own hooks. Yours run first, and any `deny` counts. You can turn off one of the project's with `/hooks disable project/NAME`.
- Hooks that ask for environment variables show their names in the question.
- `run` must name a file inside `.ben/hooks`, without links.
- Without a terminal, such as with `-p` in a script, hooks you have not allowed stay off and Ben prints a warning. `--trust` does not allow them.
- A new worktree needs its own answer.

## When a hook fails

If a hook crashes, times out or gives an answer that its event does not accept, the result depends on what it could have done.

- **Events that can answer `deny` block the action.** A broken guard never lets anything through.
- Other events continue, and Ben shows a warning. Failures in `approval_needed` are not shown. Use `ben hooks test` to check those hooks.
- If `~/.ben/hooks.json` itself is invalid, Ben stops before the next prompt and says what to fix.

## Good to know

- **A hook can never approve an action.** It can only deny, ask or change it.
- Hooks also run in subagents, with the agent's own provider and model. `before_tool` does not run for the `subagent` tool itself. Use `agent_start`.
- Tools called from [code mode](code-mode.md) run the same hooks. Servers added with `ben mcp add` go through Bash, so match `bash` and check for `ben mcp call`.
- `after_edit` covers Ben's file tools, not files that a Bash command changes.
- Stopping a turn also stops its hooks. `turn_end` does not run for a stopped turn.
- A hook's background processes end when the hook does.
- `--no-config` and `--demo` turn hooks off.
- `--pre-bash-hook` still works on its own. New setups can use `before_tool`.

[Tools and approvals](tools.md) · [Permissions and isolation](isolation.md) · [All guides](README.md)
