# Trust and execution

Start with `ben --read-only` to explore an unfamiliar repository. Decide whether to load its instructions, where Bash can write and whether workers can make changes.

## Project trust

`ben --trust` reads this directory's `AGENTS.md`, skills and project plugins for the current run. To remember this choice, use `ben trust` from the directory. Use `ben untrust` there to revoke it. Review these files before trusting a project. If the project has [hooks](hooks.md#share-hooks-with-a-project), `ben trust` lists them and asks whether to allow them. `/trust` does the same in chat.

Ben records the resolved directory, device and inode in `$BEN_HOME/trusted.json` (default `~/.ben/trusted.json`). Trust applies to that directory alone. A child directory or fresh worktree gets its own choice. Changing branches in the same directory retains trust, but hooks that changed turn off until you allow them again. `--no-config` ignores remembered trust. Project trust never auto-approves tools.

## Restrict Bash writes

```sh
ben --sandbox
ben --sandbox --pre-bash-hook "$HOME/.local/bin/check-command"
```

With `--sandbox`, Bash can write inside the current workspace. macOS uses `/usr/bin/sandbox-exec` and Linux uses `/usr/bin/bwrap` (bubblewrap, with support for namespaces). A missing or blocked launcher fails the command. Ben never retries it unconfined. The sandbox covers Bash from the model, code mode and `!command`. It allows reads outside the workspace and network access. Review commands for data exposure. Ben itself, configured hooks and other external programs launched directly by Ben run outside this Bash restriction.

The hook is a trusted executable specified by an absolute path. Keep it outside directories the agent can write. After approval, Ben sends the exact command to its standard input, with no extra newline, and waits up to five seconds. Exit 0 permits the command. Other exits, launch errors and timeouts deny it. Hook output is discarded. The same check applies under `--yes` and to commands you enter with `!`. A hook can't grant missing approvals. Both the hook and Bash receive the same limited environment.

## Try changes in a worktree

```sh
ben --worktree --sandbox -p "Add tests for the parser"
git worktree list
git -C /path/reported/by/ben status --short
```

Run from a Git repository with a commit. Ben creates a detached worktree at the current HEAD under `$BEN_HOME/worktrees/`, prints its location and runs from its root. Existing uncommitted changes stay in your original directory. Use `--worktree` for fresh tasks. To resume, change to the reported directory and use `ben -c`. Review changes in that directory and preserve any wanted work before using `git worktree remove /path/reported/by/ben`. Ben leaves worktrees in place after success, interruption and errors.

## Delegate tasks

```sh
ben --subagents --parallelism 3 --worker-depth 2
ben --worker-writes --sandbox
```

- `--subagents` enables read-only workers. Each receives only the assigned task, its own instructions, model/provider settings and its own conversation. Each can make up to five model calls, subject to a lower `--max-turns` value.
- `--worker-writes` opts into **automatic file edits in a separate Git worktree per first-level worker**. Workers can read, list, search, write and edit there. They get no Bash, code mode, project trust or saved plugins. Ben reports each path for review. Changes remain separate until you integrate them. Explicit read-only tasks such as `/review` retain read-only workers.
- `--parallelism` ranges from 1 to 4, with a default of 2. Ben batches adjacent file inspections and worker requests in call order. Coordinator writes and scripts run separately. Each agent can delegate up to four assignments per task.
- `--worker-depth` ranges from 1 to 3, with a default of 1. At depth 1 workers cannot delegate. At greater depths descendants can inspect their parent's files. Parallelism applies per agent, so increasing depth can multiply model calls and costs.
- In fullscreen chat, workers run in the background by default. See [Ask other models](#ask-other-models). Background workers cannot delegate further.
- Usage from completed workers counts toward session totals. `--max-cost` disables delegation because independent requests could exceed a shared limit. Interrupting a supervised turn also signals its workers. Completed edits stay on disk.

## Ask other models

Name a subagent to give it its own model. Any provider you have set up works, including [your own server](getting-started.md).

```text
/agents add scout omlx:qwen Search code and summarize it
/agents add reviewer grok:grok-4.7 --effort high Second opinion on changes
/agents add expert anthropic:claude-opus-5-6 --only-when-asked Hard design questions
```

Use `ben agents` for the same commands from a shell. `/agents` lists your agents and shows which ones still need a login. `/agents remove NAME` forgets one. Options go before the description.

Ask one or more agents directly in fullscreen chat.

```text
/ask reviewer Is this plan safe to roll out?
/ask scout,reviewer Where should retries live?
/ask all --diff Check my changes before I commit
```

The agents work in the background while you keep chatting. Their answers appear together once all of them finish, and Ben then compares them. Each agent gets your question and the latest exchange in the chat. `--diff` adds your uncommitted changes from Git. Follow an agent in **Tasks** (**Ctrl+T**) and press **Ctrl+X** to stop it.

Ben can also start agents during a task and pick one by its description. Adding an agent turns this on. `/tools disable subagent` turns it off and leaves `/ask` working. Use `--only-when-asked` for a model that only you should start.

- Agents follow the same rules as other workers. They can only read files and [the web](web.md#approve-sites), unless you start Ben with `--worker-writes`. Agents you start with `/ask` never edit.
- **An agent's provider receives the task, the files it reads and any attached changes.** Ben starts agents without asking, so only add providers you trust with your code. Only your own `~/.ben/settings.json` can define agents. A project cannot.
- Each agent can make up to 100 model calls in one hour. Change the call limit with `--max-turns` (1–200). Ben can start up to 16 agents per task, and up to 24 background tasks can run at once.
- Agents started together send one notification, which starts a model turn. That turn can wait for a running agent but cannot start more in the background.
- Quitting Ben, `/new` and `/resume` stop running agents and cancel their requests.

Try `/ask all Is the parser safe?` in `ben --demo` to see it without using tokens.

[Tools and approvals](tools.md) · [All guides](README.md)
