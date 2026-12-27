# Trust and execution

Ben asks for approval before running model-proposed Bash commands and file changes. Code mode uses the same approval path. `--yes` approves these actions for this invocation. `--read-only` leaves only file inspection and optional read-only research. Use that mode to explore an unfamiliar repository.

## Project trust

`ben --trust` reads this directory's `AGENTS.md`, skills and project plugins for the current run. To remember this choice, use `ben trust` from the directory. Use `ben untrust` there to revoke it. Review these files before trusting a project.

Ben records the resolved directory, device and inode in `$BEN_HOME/trusted.json` (default `~/.ben/trusted.json`). Trust applies to that directory alone. A child directory or fresh worktree gets its own choice. Changing branches in the same directory retains trust. `--no-config` ignores remembered trust. Project trust never auto-approves tools.

## Restrict Bash writes

```sh
ben --sandbox
ben --sandbox --pre-bash-hook "$HOME/.local/bin/check-command"
```

With `--sandbox`, Bash can write inside the current workspace. macOS uses `/usr/bin/sandbox-exec` and Linux uses `/usr/bin/bwrap` (bubblewrap, with support for namespaces). A missing or blocked launcher fails the command. Ben never retries it unconfined. The sandbox covers Bash from the model, code mode and `!command`. It allows reads outside the workspace and network access. Review commands for data exposure. Ben itself, configured hooks and other external programs launched directly by Ben run outside this Bash restriction.

The hook is a trusted executable specified by an absolute path. Keep it outside directories the agent can write. After approval, Ben sends the exact command to its standard input, with no extra newline, and waits up to five seconds. Exit 0 permits the command. Other exits, launch errors and timeouts deny it. Hook output is discarded. The same check applies under `--yes` and to commands you enter with `!`. A hook can't grant missing approvals. Both the hook and Bash receive the same limited environment.

## Try changes in a worktree

```sh
ben --worktree --sandbox --files -p "Add tests for the parser"
git worktree list
git -C /path/reported/by/ben status --short
```

Run from a Git repository with a commit. Ben creates a detached worktree at the current HEAD under `$BEN_HOME/worktrees/`, prints its location and runs from its root. Existing uncommitted changes stay in your original directory. Use `--worktree` for fresh tasks. To resume, change to the reported directory and use `ben -c`. Review changes in that directory and preserve any wanted work before using `git worktree remove /path/reported/by/ben`. Ben leaves worktrees in place after success, interruption and errors.

## Delegate tasks

```sh
ben --subagents --parallelism 3 --worker-depth 2
ben --worker-writes --sandbox --files
```

- `--subagents` enables read-only workers. Each receives only the assigned task, its own instructions, model/provider settings and its own conversation. Each can make up to five model calls, subject to a lower `--max-turns` value.
- `--worker-writes` opts into **automatic file edits in a separate Git worktree per first-level worker**. Workers can read, list, search, write and edit there. They get no Bash, code mode, project trust or saved plugins. Ben reports each path for review. Changes remain separate until you integrate them. Explicit read-only tasks such as `/review` retain read-only workers.
- `--parallelism` ranges from 1 to 4, with a default of 2. Ben batches adjacent file inspections and worker requests in call order. Coordinator writes and scripts run separately. Each agent can delegate up to four assignments per task.
- `--worker-depth` ranges from 1 to 3, with a default of 1. At depth 1 workers cannot delegate. At greater depths descendants can inspect their parent's files. Parallelism applies per agent, so increasing depth can multiply model calls and costs.
- Usage from completed workers counts toward session totals. `--max-cost` disables delegation because independent requests could exceed a shared limit. Interrupting a supervised turn also signals its workers. Completed edits stay on disk.
