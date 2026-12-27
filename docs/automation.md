# Automation and history

Run `ben -p "task"` or `ben run "task"` for a single answer. Use `-p -` to read the prompt from stdin. Add `--read-only` to let Ben inspect project files without running shell commands or changing files.

```sh
ben run "Explain the latest change"
git diff | ben --no-session --read-only -p -
ben --read-only --json -p "/review inspect the parser"
```

## Consume output

Headless runs print the answer to stdout and tool activity to stderr. Ben keeps the model's original Markdown. Without an interactive terminal, Ben denies commands and writes that need approval unless you specify `--yes`. Review [Tools and approvals](tools.md) before automating edits.

With `--json`, stdout carries one JSON object per line. Each event includes `type`, `content` and an optional tool `name`. Types include `delta`, `progress`, `tool`, `result`, `answer` and `error`. A successful run ends with the complete `answer` and cumulative session [usage counters](reliability.md#while-chatting). If you assemble the answer from deltas, avoid printing the final answer a second time.

Use `--no-stream` for buffered output. ChatGPT plan requests still stream over HTTP and Ben waits for the completion event before running any tools.

## Resume a conversation

The working directory determines the session list. Run these commands from the project you want to work on.

```sh
ben                       # Start a new chat
ben sessions              # List saved chats in this directory
ben sessions --all        # Include other projects
ben -c                    # Continue the latest chat here
ben resume SESSION_ID     # Reopen by ID
ben stats                 # Total recorded usage across sessions
```

In chat, use `/sessions` to list saved conversations and `/resume` to reopen the latest one. Use `/resume ID` for a specific conversation.

## Edit or disable history

Use `/transcript` to find the current chat's JSON file. Edit the array between tasks, keeping tool calls and their results paired in order. Ben checks edits before the next task and never replays saved calls. See [Recovery and local data](reliability.md#reliability-and-local-data) for checkpoint and rollback behavior.

Ben stores completed rounds in plaintext under `~/.ben/sessions/`. These files contain prompts, replies and tool results. For ChatGPT they can also include encrypted reasoning items for replay. Rich chat saves up to 100 recent inputs per project in `history.json` for arrow-key recall.

Use `--no-session` to skip conversation, input and usage storage. Set `BEN_HOME` to an absolute directory to relocate settings and history. Keep that directory private.

[All guides](README.md)
