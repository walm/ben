# Build a client for Ben

`ben acp` lets a desktop app, an editor or a web backend run Ben. It speaks the [Agent Client Protocol](https://agentclientprotocol.com) (ACP), versions 1 and 2. Your app starts Ben as a child process, writes one JSON-RPC message per line to its standard input and reads one per line from its standard output.

- [Start here](#start-here)
- [Choose a version](#choose-a-version)
- [A first prompt](#a-first-prompt)
- [Show the work](#show-the-work)
- [Ask for approval](#ask-for-approval)
- [Models, effort and approval mode](#models-effort-and-approval-mode)
- [Saved chats](#saved-chats)
- [Web tools](#web-tools)
- [Your own tools (MCP)](#your-own-tools-mcp)
- [Several chats and background work](#several-chats-and-background-work)
- [Sign-in](#sign-in)
- [Stats](#stats)
- [Errors](#errors)
- [Limits](#limits)
- [Build without spending tokens](#build-without-spending-tokens)

## Start here

One `ben acp` process serves one user and as many as 32 open chats. Keep it running while your app is open. Close its standard input to end it: Ben stops running commands and exits.

Most languages have an ACP library that handles the messages for you. See the [official list](https://agentclientprotocol.com/libraries/typescript).

Read standard output as lines of UTF-8 and do not assume a length. One line can hold a whole file or image. Ben reads lines of up to 12 MiB. Standard error is for people, so send it to your log.

**Web apps:** a browser cannot start a process, and Ben does not open a network port. Run `ben acp` from your own backend and pass messages over your own authenticated connection, such as a WebSocket. Anyone who can send messages to Ben can read files and run commands as the user it runs as. Start one process per user, and check the `cwd` yourself before you pass it on.

Flags given before or after `acp` are the defaults for every chat:

```sh
ben acp                     # the user's own settings
ben acp --subagents         # let Ben hand work to agents
ben --read-only acp         # the client cannot turn on edits or commands
ben --demo acp              # no provider, no tokens
```

## Choose a version

Ask for the newest version you support. Ben answers with the version the connection will use.

| | Version 1 | Version 2 (preview) |
| --- | --- | --- |
| Status | Stable | May still change |
| A prompt is answered | When the turn ends | When Ben has accepted it |
| Prompt sent during a turn | Waits for its turn | Joins the running turn |
| Command output | Text in the tool call | A terminal with live output |
| File changes | Old and new text | A git patch |
| Commands in the background | No | Yes |
| Agents as chats of their own | If you send `subagents` | Yes |

Version 1 is the safer start. Version 2 suits an app that shows work in progress after an answer.

Version 1:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1,"clientCapabilities":{"subagents":{},"session":{"notices":{},"compaction":{}}}}}
```

Version 2:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":2,"info":{"name":"my-app","version":"1.0.0"},"capabilities":{}}}
```

Only send a capability you handle. In version 1, `subagents` also means Ben may continue a chat by itself when its agents report, after the prompt was answered.

## A first prompt

Open a chat in a folder. The path must be absolute.

```json
{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/Users/me/project","mcpServers":[]}}
```

The answer has the `sessionId` and the [settings](#models-effort-and-approval-mode) to show. Then send a prompt:

```json
{"jsonrpc":"2.0","id":3,"method":"session/prompt","params":{"sessionId":"1798839159808645000-71599","prompt":[{"type":"text","text":"What does this project do?"}]}}
```

Ben sends `session/update` notifications while it works:

```json
{"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"1798839159808645000-71599","update":{"sessionUpdate":"agent_message_chunk","messageId":"mImrteDgPozE592V-1","content":{"type":"text","text":"It is a "}}}}
```

Join the chunks that share a `messageId`. The text is Markdown.

**Version 1** answers the prompt when the turn ends:

```json
{"jsonrpc":"2.0","id":3,"result":{"stopReason":"end_turn"}}
```

**Version 2** answers at once with the `messageId` of the user's message. Follow `state_update` to know what the chat is doing:

```json
{"jsonrpc":"2.0","id":3,"result":{"messageId":"mImrteDgPozE592V"}}
{"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"…","update":{"sessionUpdate":"state_update","state":"running"}}}
{"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"…","update":{"sessionUpdate":"state_update","state":"idle","stopReason":"end_turn"}}}
```

`state` is `running`, `requires_action` while an approval is open, or `idle`. Send an `idempotencyKey` with a prompt if you may send it twice. Ben runs it once.

`stopReason` is `end_turn`, `max_turn_requests` when the turn limit was reached, or `cancelled`. In version 2 it can also be `error`, with the reason in `error`.

To stop a turn, send a notification. Ben keeps the chat and every finished change:

```json
{"jsonrpc":"2.0","method":"session/cancel","params":{"sessionId":"1798839159808645000-71599"}}
```

### What a prompt can hold

| Block | Use |
| --- | --- |
| `text` | The prompt. `/commands` and `$skills` work as in the terminal. |
| `image` | PNG, JPEG, GIF or WebP as base64, up to four. The model must support images. |
| `resource_link` | A file the user mentioned. A `file://` address becomes an `@file`. |
| `resource` | Text the user attached, such as a selection. |

The available `/commands` arrive in `available_commands_update` in version 1, and in `availableCommands` with the chat in version 2.

## Show the work

Each tool call has a `toolCallId`. Version 1 sends `tool_call` first and `tool_call_update` after that. Version 2 only sends `tool_call_update`. Merge each update into what you have: a missing field did not change, and `content` replaces the old content.

```json
{"sessionUpdate":"tool_call","toolCallId":"mImrteDgPozE592V-1.0","status":"in_progress","name":"edit","title":"Edit src/main.py","kind":"edit","locations":[{"path":"/Users/me/project/src/main.py"}],"rawInput":{"path":"src/main.py","oldText":"a","newText":"b"}}
```

`status` ends as `completed`, `failed` or, in version 2, `cancelled`.

**Changes** in version 1 have both texts. `oldText` is `null` for a new file.

```json
{"type":"diff","path":"/Users/me/project/src/main.py","oldText":"a\n","newText":"b\n"}
```

In version 2 they are a patch with absolute paths:

```json
{"type":"diff","changes":[{"operation":"modify","path":"/Users/me/project/src/main.py","fileType":"text"}],"patch":{"format":"git_patch","text":"diff --git …"}}
```

**Commands** in version 1 put the last 8 KB of output in the tool call while they run. In version 2 the tool call points to a terminal, and output arrives as base64 bytes:

```json
{"sessionUpdate":"terminal_update","terminalId":"…-terminal","command":"npm test","cwd":"/Users/me/project"}
{"sessionUpdate":"terminal_output_chunk","terminalId":"…-terminal","data":"b25lCg=="}
{"sessionUpdate":"terminal_update","terminalId":"…-terminal","exitStatus":{"exitCode":0}}
```

Other updates:

| Update | Meaning |
| --- | --- |
| `agent_thought_chunk` | A summary of the model's reasoning, if it has one |
| `usage_update` | Tokens in the context, its size and the estimated cost. Version 1 sends a size of `0`, and version 2 leaves it out, when Ben does not know it. |
| `session_info_update` | The chat's title and when it changed |
| `compaction_update` | Ben is summarizing older messages |
| `notice` | Something to tell the user that is not part of the chat |

Ignore updates you do not know.

## Ask for approval

Ben asks before an edit or a command, unless the approval mode allows it. This is a request, so answer with its `id`. Version 1:

```json
{"jsonrpc":"2.0","id":"1.1","method":"session/request_permission","params":{"sessionId":"…","toolCall":{"toolCallId":"…","name":"bash","title":"npm test","kind":"execute","rawInput":{"command":"npm test"}},"options":[{"optionId":"allow-once","name":"Allow once","kind":"allow_once"},{"optionId":"allow-all","name":"Allow all for this prompt","kind":"allow_always"},{"optionId":"reject-once","name":"Deny","kind":"reject_once"}]}}
```

```json
{"jsonrpc":"2.0","id":"1.1","result":{"outcome":{"outcome":"selected","optionId":"allow-once"}}}
```

In version 2 the tool is in `subject`. It is `{"type":"command","command":"npm test",…}` for a command and `{"type":"tool_call","toolCall":{…}}` for the rest. There is a `title` to show as the question.

- An edit shows its change in the request, before it happens.
- `title` can be shortened. Show the full command from `rawInput.command` or `subject.command`.
- Only show the options you get. Ben leaves out "Allow all" when a [hook](hooks.md) asks for a person.
- Any other answer, or an error, denies the request.
- After you send `session/cancel`, close open questions. Version 1 clients answer them with `{"outcome":{"outcome":"cancelled"}}`. In version 2 Ben takes them back with `$/cancel_request`.

## Models, effort and approval mode

Every chat has three settings. They come as `configOptions` when you open it. Draw a menu for each from its `options`:

```json
{"id":"model","name":"Model","category":"model","type":"select","currentValue":"chatgpt:gpt-5","options":[{"value":"chatgpt:gpt-5","name":"gpt-5","description":"chatgpt"}]}
```

| Setting | Values |
| --- | --- |
| `mode` | `read-only`, `ask`, `auto` (edits without asking) or `full` (commands too) |
| `model` | `provider:model` for every provider that is set up |
| `effort` | `default`, `low`, `medium` or `high` |

The name of a setting is in `id` in version 1 and in `configId` in version 2. To change one, at any time:

```json
{"jsonrpc":"2.0","id":4,"method":"session/set_config_option","params":{"sessionId":"…","configId":"model","value":"grok:grok-4"}}
```

Ben fetches the list of models in the background. Replace your menus when a `config_option_update` arrives. Version 1 clients can also use `modes` and `session/set_mode`.

`session/options` with a `cwd` returns the same settings without opening a chat. Use it for a "New chat" screen, then pass the user's choices to `session/new`:

```json
"configOptions":[{"type":"id","configId":"mode","value":"auto"}]
```

To add to Ben's instructions, pass a `systemPrompt`. With `"mode":"override"` you replace them:

```json
"systemPrompt":{"mode":"append","content":[{"type":"text","text":"Answer in Swedish."}]}
```

**Trust:** Ben reads a project's own instructions, skills and hooks only when the user [trusts](getting-started.md) the folder with `ben trust`. `--trust` and a wider `--mode` from the command line count only for chats in the folder where you started Ben. Chats in other folders start with `ask`.

## Saved chats

Ben saves each chat after its first prompt, in the same place as the terminal. A chat started in your app can go on in the terminal with `ben resume ID`, and the other way around. Use a chat in one place at a time.

```json
{"jsonrpc":"2.0","id":5,"method":"session/list","params":{"cwd":"/Users/me/project"}}
```

```json
{"jsonrpc":"2.0","id":5,"result":{"sessions":[{"sessionId":"…","cwd":"/Users/me/project","title":"Fix the parser","updatedAt":"2027-01-01T21:35:35Z"}],"nextCursor":"…"}}
```

Leave out `cwd` to list every project. The newest is first. If there is a `nextCursor`, send it as `cursor` for the next 50.

| To | Version 1 | Version 2 |
| --- | --- | --- |
| Reopen with its messages | `session/load` | `session/resume` with `"replayFrom":{"type":"start"}` |
| Reopen without them | `session/resume` | `session/resume` |

Pass the chat's own `cwd`. Ben sends the old messages as updates, with the same ids as before, and answers after the last one. Past edits are shown in full in version 1. In version 2 they only have the tool's result.

- `session/set_title` renames a chat. Ben uses the first prompt until then.
- `session/close` ends a chat and its background work. It stays in the list.
- `session/delete` removes a chat and its history for good.

## Web tools

Ben offers `web_search` and `web_fetch` with the settings from `ben web` on that computer. Their kinds are `search` and `fetch`. Ben asks for permission before it opens a new site, also in `read-only` mode, and `rawInput.url` holds the address. Show the source links in an answer as links. See [Web search and pages](web.md).

## Your own tools (MCP)

Your app can give Ben more tools by sending [MCP](https://modelcontextprotocol.io) servers with a chat. Ben starts or connects to each one and offers its tools to the model. Use this to let Ben work with something in your app.

A local server, which Ben runs in the chat's folder:

```json
"mcpServers":[{"type":"stdio","name":"tickets","command":"/opt/my-app/tickets-server","args":["--stdio"],"env":[{"name":"TICKETS_KEY","value":"…"}]}]
```

A server on the network:

```json
"mcpServers":[{"type":"http","name":"docs","url":"https://example.com/mcp","headers":[{"name":"Authorization","value":"Bearer …"}]}]
```

- Send the list with `session/new`, `session/load` and `session/resume`. Ben does not save it, so send it again each time. The new list replaces the old one. Leaving it out means none.
- In version 1, leave out `type` for a local server. Version 2 needs it.
- `command` must be an absolute path. It runs without a shell, with a small environment plus your `env`.
- Use HTTPS. Plain HTTP only works for `localhost` and `127.0.0.1`. The older `sse` type is refused.
- A tool is called `mcp_SERVER_TOOL`, such as `mcp_tickets_search`. Ben asks before each call, except in `full` mode. There are no such tools in `read-only` mode.
- A server stays connected while the chat is open. The first prompt waits up to 20 seconds for servers that are starting.
- If a server does not start, the chat goes on without it and you get a `notice`. If it stops later, Ben connects again with the next prompt.
- A call can take five minutes. Results are text. Ben leaves out images and audio.
- A chat can have 32 servers and 100 of their tools. Agents do not get them.

**Security:** a local server is a program that Ben starts without asking. Never take one from a project's files or from the model's answer without showing the user the exact command first. Values in `env` and `headers` only go to that server. Ben does not save them, show them to the model or put them in messages.

Servers the user added with [`ben mcp add`](integrations.md) keep working as before.

## Several chats and background work

Chats run at the same time, each in its own process. A slow or broken chat does not hold up another. Always look at `sessionId` before you handle an update.

With `--subagents`, Ben can hand work to agents, and `/ask` puts one question to several models. Each agent is a chat of its own:

```json
{"sessionUpdate":"subagent_update","sessionId":"….agent-1","title":"Review the tests","description":"reviewer · grok:grok-4","capabilities":{"cancel":{}},"state":{"state":"running"}}
```

Its messages have the agent's `sessionId`. You can stop it with `session/cancel`. It does not take prompts and is not in the list of chats. When its agents are done, Ben continues the parent chat by itself.

In version 2, commands can also run in the background. `state_update` then lists everything that still runs, even when the chat is idle:

```json
{"sessionUpdate":"state_update","state":"idle","stopReason":"end_turn","background":[{"type":"terminal","terminalId":"background-2"},{"type":"subagent","sessionId":"….agent-1"}]}
```

Stop a command with `terminal/cancel` and its `terminalId`. `session/cancel` on the chat does not stop background work.

## Sign-in

Ben uses the accounts and keys the user already has. `auth/status` tells you whether the current provider is ready:

```json
{"jsonrpc":"2.0","id":6,"result":{"state":"authenticated","accounts":[{"label":"ChatGPT","active":true,"email":"me@example.com"}]}}
```

`authMethods` from `initialize` lists the ways to sign in:

- **ChatGPT** and **Grok** open the user's browser. Send `authenticate` in version 1 or `auth/login` in version 2, with the `methodId`. The answer comes when the user is done. Send `$/cancel_request` to give up.
- **API keys** are typed into a terminal, never sent through the protocol. Ben lists them if you send the capability `"auth":{"terminal":true}` in version 1, or `"auth":{"terminal":{}}` in version 2. Run the same Ben command with the method's `args` added, in a terminal the user sees.

A browser sign-in finishes on the computer where Ben runs. For a web app on another machine, sign in there first with `ben login`.

`logout`, or `auth/logout` in version 2, signs out of the current provider. New chats use the new account. Open chats keep the provider they have.

## Stats

Ben adds one method of its own. It works when `_meta` in Ben's capabilities has `com.github.walm.ben/stats`:

```json
{"jsonrpc":"2.0","id":7,"method":"_ben/stats","params":{"sessionId":"…"}}
```

| Field | Meaning |
| --- | --- |
| `usage` | Totals for the chat, agents included. `cost_usd_nanos` is billionths of a dollar. |
| `rows` | The same per prompt, agent and model, with `tokensPerSecond` |
| `prompts` | Each prompt's text and how long it took |
| `contextUsed`, `contextSize` | Tokens in the context and its limit |
| `workedMs`, `tools`, `failedTools`, `files` | Time worked, tool calls and changed files |

Add up `rows` to compare models or agents. The `/stats` command gives the same as text.

## Errors

| Code | Meaning | What to do |
| --- | --- | --- |
| `-32000` | The provider needs a sign-in, or a sign-in failed | Show the sign-in methods |
| `-32002` | Unknown chat | Refresh the list |
| `-32022` | Unsupported version | Ask for 1 or 2 |
| `-32600` | Invalid message, or one out of order | Fix the client |
| `-32601` | Unknown method in this version | Fix the client |
| `-32602` | Invalid value. The message says which. | Fix the client |
| `-32603` | Something failed while Ben worked | Show the message |
| `-32800` | Cancelled | Nothing |

If one chat ends unexpectedly, its open requests get `-32603`. Reopen it with `session/load` or `session/resume`.

## Limits

- One folder per chat. `additionalDirectories` is ignored.
- No audio, and no branching from an older message.
- A chat without a prompt is not saved.
- Files are read and written by Ben on its own computer. It does not use the client's file or terminal methods.
- A prompt holds up to four images, 4 MiB together. One message is at most 12 MiB.

## Build without spending tokens

```sh
ben --demo acp
```

Ben plays made-up scenes offline, with the same messages as a real chat. Send `menu` to see the scenes. `edit` shows a change and `approvals` asks before a command. Demo chats are not saved.

To see the messages, type them yourself:

```sh
ben --demo acp <<'EOF'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1}}
EOF
```

Ben is checked with the official [ACP test kit](https://github.com/agentclientprotocol/acp-tck). You can use it to compare what you see:

```sh
uvx --from git+https://github.com/agentclientprotocol/acp-tck acp-tck -- ben acp
```

[All guides](README.md)
