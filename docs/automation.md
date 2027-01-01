# Automation and history

Run `ben -p "task"` or `ben run "task"` for a single answer. Use `-p -` to read the prompt from stdin. Add `--read-only` to let Ben inspect project files without running shell commands or changing files.

```sh
ben run "Explain the latest change"
git diff | ben --no-session --read-only -p -
ben --read-only --json -p "/review inspect the parser"
```

## Consume output

Headless runs print the answer to stdout and tool activity to stderr. Ben keeps the model's original Markdown. Without an interactive terminal, Ben denies any request that needs approval. Use `--mode auto` to allow workspace edits through the native file tools while keeping model-requested Bash disabled in headless runs. Only `--mode full` or `--yes` pre-approves Bash. Review [Tools and approvals](tools.md) before automating edits.

With `--json`, stdout carries one JSON object per line. Each event includes `type`, `content` and an optional tool `name`. Types include `delta`, `progress`, `tool`, `result`, `hook`, `answer` and `error`. A successful run ends with the complete `answer` and cumulative session [usage counters](reliability.md#while-chatting). If you assemble the answer from deltas, avoid printing the final answer a second time.

Use `--no-stream` for buffered output. ChatGPT plan requests still stream over HTTP and Ben waits for the completion event before running any tools.

## Run a worker for each input item

`ben each` gives every nonempty input line to an independent [worker](isolation.md#delegate-tasks). Each worker starts with a fresh conversation and can inspect the current workspace. Ben sends the tasks directly to workers, without a coordinating model call.

```sh
printf '%s\n' main.blood options.blood | ben each 'Find a missing test for {}'
git ls-files -z '*.blood' | ben each -0 -j 3 --json 'Review {} and cite line numbers'
```

Ben substitutes each `{}` in the prompt with the item as a JSON string. With no placeholder, Ben appends the quoted item. Use `-0` or `--null` for NUL-separated items, including multiline text. Ben preserves spaces and duplicates. File tools still reject paths containing control characters, colons or backslashes.

- Set `-j`, `--jobs` or `--parallelism` to 1–4 concurrent workers. The default is two. Each worker gets up to five model calls and five minutes. Use `--max-turns` to lower the call limit. Batches do not support nested workers, resuming or `--max-cost`.
- Ben checks the entire input before starting. The limits are 1 MiB of UTF-8 input, 64 KiB per expanded assignment and 128 read-only items. Empty input is an error.
- Progress goes to stderr. Answers go to stdout in input order. Ben clips each worker's report at 8 KiB and marks truncated results. A failed item leaves the rest running and makes Ben exit with a nonzero status. Ctrl+C stops the batch.
- With `--json`, each line contains `index` (starting at 1), `item`, `ok`, `answer`, `error` and `usage`. Usage is per item and can be null if the worker could not report it.

### Try isolated edits

```sh
printf '%s\n' main.blood options.blood | ben each --worker-writes 'Improve the comments in {}'
```

Only `--worker-writes` allows edits. This option approves file changes in a separate detached Git worktree per item, up to 16 items. Worktrees start at HEAD, so uncommitted changes stay in your original checkout. Workers have no shell or code mode. Ben prints each worktree path (the `worktree` field in JSON) and leaves changes there for review, including after errors. Inspect the paths with `git worktree list`, `git -C PATH status --short` and `git -C PATH diff`. Ben never merges changes automatically.

## Resume a conversation

The working directory determines the session list. Run these commands from the project you want to work on.

```sh
ben                       # Start a new chat
ben sessions              # List saved chats in this directory
ben sessions --all        # Include other projects
ben -c                    # Continue the latest chat here
ben resume SESSION_ID     # Reopen by ID
ben stats                 # Usage across sessions, by model
ben stats compare --json  # Compare named runs
```

In chat, use `/sessions` to list saved conversations and `/resume` to reopen the latest one. Use `/resume ID` for a specific conversation.

## Edit or disable history

Use `/transcript` to find the current chat's JSON file. Edit the array between tasks, keeping tool calls and their results paired in order. Ben checks edits before the next task and never replays saved calls. See [Recovery and local data](reliability.md#reliability-and-local-data) for checkpoint and rollback behavior.

Fullscreen chat records an optional `timestamp` in Unix seconds on prompts and replies. The reply’s `elapsed_ms` measures time since the turn started. If trimming whitespace or expanding a skill changes a prompt, `original_prompt` preserves what you typed for display and copying. Ben excludes these three fields from model requests.

Ben stores completed rounds in plaintext under `~/.ben/sessions/`. These files contain prompts, replies and tool results. For ChatGPT they can also include encrypted reasoning items for replay. Rich chat saves up to 100 recent inputs per project in `history.json` for arrow-key recall.

Use `--no-session` to skip conversation, input and usage storage. Set `BEN_HOME` to an absolute directory to relocate settings and history. Keep that directory private.

[All guides](README.md)
