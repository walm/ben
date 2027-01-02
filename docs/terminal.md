# Terminal guide

Run `ben` in the project you want to work on. Type a request, then press **Enter**. Try `ben --read-only` for a session limited to inspection.

## Fullscreen chat

On an interactive terminal, Ben keeps your draft and status bar at the bottom of the window. Your messages have a shaded background. Ben’s replies, thinking summaries, Bash commands and subagent tasks each have a distinct label. Quitting with `/q` restores your original terminal screen.

In Git projects, the header shows the current branch beside the path, for example `(feature/ui-settings =1!18?2)`. `=` counts staged files, `!` unstaged changes or conflicts, and `?` untracked files. A partially staged file counts in both columns. Zero counts are hidden. The header refreshes when Ben returns to the prompt.

| Control | Action |
| --- | --- |
| **F1** or **Help** | Toggle help without losing your draft, even while Ben works. |
| **PgUp/PgDn** or **Shift+↑/↓** | Scroll the conversation by page. Use the mouse wheel for smaller steps. |
| **↑/↓** while scrolled up | Move one line at a time. |
| **Scroll to bottom** or **Esc** | Return to the latest output. The button appears above the prompt while you are scrolled up. |
| **Ctrl+O** | Expand or collapse the latest saved panel in place. |
| **Drag** | Select visible text in the conversation or task output. Release to copy it. |
| **⧉** or **Copy** | Copy the original prompt, a full Markdown reply or just one code block. |
| **Ctrl+Y** | Copy the latest completed code block. |
| **Ctrl+B** | Move a running Bash command to Tasks and keep chatting. |
| **Ctrl+T** or `/tasks` | Open or close Tasks. You can also click **Tasks** in the header. |
| **Ctrl+X** in Tasks | Stop the selected background command and its process group. |
| **Esc** in Tasks | Close the sidebar and return to the conversation. |

Tasks shows live commands and subagents, plus the eight most recent completed jobs. Select a row with **↑/↓** or a click. Use **PgUp/PgDn** or the wheel over the sidebar to scroll the selected preview. It holds up to the last 8 KiB per task. The sidebar fills the transcript area on narrow terminals. Your draft stays available.

Use `ben --inline` for the original scrolling interface. It keeps output in terminal history and offers a temporary **Ctrl+O** hint after a collapsed panel. **PgUp** opens the recent output viewer there. Piped input, redirected output and `TERM=dumb` keep their plain behavior.

## Message timeline

Once a chat has four messages, a short column of ticks appears halfway down its left edge when the conversation is at least 72 columns wide. Each tick is a message. Ticks are gray, except red for errors, yellow for context compactions and the accent color for bookmarks. Longer, brighter ticks are the messages on screen, and they move as you scroll. With `NO_COLOR`, errors show as `!`, compactions as `≡` and bookmarks as `◆`.

| Control | Action |
| --- | --- |
| **Hover** | Preview the message. Two ticks share a row, so point at the left half for the upper one and the right half for the lower one. |
| **Click** | Jump to it. |
| **Right-click** | Add or remove a bookmark. |
| **Wheel** over the ticks, or click **↑/↓** | Reach older or newer ticks when there are more than fit. |
| **Ctrl+K** at the prompt | Bookmark the hovered or current message. |
| **Ctrl+L** at the prompt | Browse with the keyboard, even in a narrow terminal. |

While browsing, use **↑/↓** or **Home/End** to select, **B** to bookmark, **N/P** to visit bookmarks, **Enter** to jump and **Esc** to close. Your draft stays in place.

Bookmarks are saved beside the chat and return with `/resume`. They are never sent to the model. Turn the timeline off under **Settings**.

## Restart after an update

After installing a new version, type `/restart` at the chat prompt. Ben loads the executable from disk in the same terminal and reopens this conversation, even if another chat was saved more recently. It keeps the current approval mode and reuses the launch options. It skips one-time actions such as attaching an image or creating a worktree.

If background tasks are running, Ben asks before stopping them. Press **Enter** or **Esc** to cancel and keep them running. Type **y** and press **Enter** to stop all of them and restart. This question also appears in Full mode.

Only saved conversation history carries over. Copy any task output you need first. With `--demo` or `--no-session`, Ben keeps the current chat open because there is no saved transcript to resume.

## Background commands

If a foreground command is taking longer than expected, press **Ctrl+B** when you see the shortcut in the status bar. Ben moves the same process into **Tasks**, keeps its earlier output and leaves your draft and queued prompts intact. The shortcut works for `!command`, Bash calls in `/code` and commands the agent runs. In tmux with its default prefix, press **Ctrl+B** twice to send the shortcut to Ben.

Use `/bg` in fullscreen chat to start a local command and keep typing. Try this from any directory.

```text
/bg for i in {1..30}; do echo "step $i"; sleep 1; done
```

Ben opens **Tasks** and selects the new job. Its output includes both standard output and errors. The header shows how many background commands are running. Close Tasks with **Esc** and come back with **Ctrl+T**. Select a command with **↑/↓** or a click, then press **Ctrl+X** to stop it immediately. This leaves your draft, other tasks and the current conversation intact.

You can run up to 24 background tasks at a time, including agents. When all slots are full, **Ctrl+B** leaves the command in the foreground. Stop a task and try again. Use non-interactive commands and leave off the trailing `&`. Ben supplies no terminal input to them. Background commands continue while you chat, read help or edit a prompt externally. Quitting Ben stops all remaining jobs. Background commands require fullscreen chat with Bash enabled.

### Let the agent run a task

Try asking “Run the test suite in the background. When it finishes, check the log and explain any failures.” Look for **Background Bash** on the approval screen. The agent gets a task number immediately and can continue working. When the task exits or you stop it, Ben sends a status notification to the agent as soon as the current turn and any open dialog finish. The agent can then ask for the [task output](tools.md#background-tools). The notification starts a model turn that can use tokens and the session’s usual permissions.

When you press **Ctrl+B** on an agent command, the agent receives the task number and gets the same completion notification. Commands you start with `/bg`, `!` or `/code` stay local. They never trigger a model call and the agent’s task tool cannot read their logs. Switching conversations with `/new` or `/resume` stops jobs started by the previous agent and drops its saved logs. Your own running commands remain in Tasks.

## Try it offline

Start `ben --demo` to use a fake model without signing in. Ben welcomes you with a list of things to try. Enter one of these words as a prompt, or anything else for a short tour. `menu` shows the list again.

| Prompt | What to try |
| --- | --- |
| `think` | Expand the simulated thinking summary. |
| `command` or `fail` | Watch a passing or failing test run, then click the collapsed line count. |
| `files`, `script` or `mcp` | See Ben use file tools, [code mode](code-mode.md) and an [MCP server](integrations.md). |
| `web` | See a made-up [web search](web.md) and the page Ben opened. |
| `plan` | Read a plan with a list and a table. |
| `edit` | Approve a made-up edit and see its diff. Then try `/undo`, `/redo` and `/diff`. |
| `approvals` | Try **A + Enter** to allow both simulated actions. Send `approve` next to see that Ben asks again. |
| `hooks` | See one [hook](hooks.md) ask before a push and another send Ben back to work. |
| `secrets` | Compare what you see with what the model sees when Ben [hides a password](tools.md#secrets). |
| `tasks` | Open Tasks with **Ctrl+T** and compare two subagent results. |
| `stats` | Fill the chat with a made-up task, then type `/stats` to explore [tokens, speed and cost](stats.md). |
| `/ask all Is it safe?` | Ask two simulated agents in the background and compare their answers. |
| `long` | Scroll a long report while drafting another prompt. |
| `chat` | Check headings, links, quotes and tables. |
| `code` | Copy the whole Markdown reply or just the JSON or TypeScript example. |
| `timeline` | Fill the chat with sample messages, an error and a compaction, then try the [message timeline](#message-timeline). |
| `compact` | See how Ben marks a summarized chat. |

The demo simulates usage statistics, tool events and edits. Its edit exists only in memory, so undo never touches a file. The demo skips model requests, session storage and user settings. Direct shell commands, code mode, account changes and integrations are disabled. The editor and file picker still use your local environment.

## Find a command

Press **F1** or click **Help** in the header to open help. Ben keeps working behind it. If Ben needs approval, help closes so you can review the request. At the prompt, `/help` and `/h` also open help. Scroll with the wheel, arrows or **PgUp/PgDn**. **Home/End** jump to the ends. Press **Esc**, **q** or **Enter** to close it, or click outside. The reference leaves the transcript unchanged. From the shell, `ben --help` groups commands and flags by topic. Add `--help` to a command for its own page, such as `ben mcp --help`. In chat, this works for `/agents`, `/provider`, `/web`, `/mcp`, `/plugins` and `/hooks`. Redirected help and `NO_COLOR=1` use plain text.

Type `/` at the start of a prompt and keep typing to filter commands and available skills. Use **↑** and **↓** to select a match. **Tab** fills in the draft. Try typing `/t enable c` and pressing **Tab** to complete `/t enable codemode`.

After you move the selection, **Enter** fills the draft so you can review it. Press **Enter** again to submit. **Esc** closes the menu and restores history navigation.

| Shortcut | Command | What it does |
| --- | --- | --- |
| `/h` | `/help` | Browse commands by task, with aliases, argument syntax and shortcuts. |
| `/m` | `/model` | Show the model, list choices with `/m --list`, or switch with `/m 2` or `/m provider:model`. |
| `/e` | `/effort` | Select `low`, `medium`, `high` or `default` for compatible models. |
| `/view` | `/image` | Queue an image from a local path, or clear attachments with `/image clear`. |
| `/t` | `/tools` | Show tools or change them for this chat. |
| `/s` | `/stats` | See [tokens, speed and cost](stats.md) by model, agent and prompt. |
| | `/price` | Show or change prices per model. |
| `/q` | `/quit` | Exit Ben. |

Append `--save` to `/model`, `/effort`, `/tools`, `/sandbox`, `/verbose` or `/prompt` to update your defaults. For example, `/effort medium --save`.

Use `/hooks` to manage [hooks](hooks.md), `/trust` to trust the current project and choose whether its hooks may run, and `/agents` and `/ask` to work with [other models](isolation.md#ask-other-models).

## Settings and themes

Click **Settings** beside Help at the prompt or open `/settings` in fullscreen chat to edit the theme, reasoning effort, verbose tool output, automatic compaction, animation, the maximum model calls per task and the message timeline. **Classic** keeps the original colors. **Blood** previews rose accents and dark red message backgrounds. `NO_COLOR` disables styling in either theme. Set `BEN_NO_ICONS=1` to display **Copy** instead of the copy icon.

Use **↑/↓** to select a row and **←/→** or **Space** to change it, or click a row. **Tab** cycles the save destination. **Enter** applies the changes; **Esc** or a click outside cancels the preview.

- **Session** applies changes until you quit or restart. This is the only choice with `--no-config` or `--demo`.
- **Project** saves just the changed fields for the current working directory in `$BEN_HOME/projects/` (normally `~/.ben/projects/`), not in your checkout.
- **Global** updates the changed defaults in `$BEN_HOME/settings.json`.

Project overrides take precedence over global defaults. Explicit command-line options take precedence over both. Use `/models` to switch models.

## Pick a model

Type `/models` and press **Enter**. The check mark shows the current model. Start typing a provider or model name to filter the list, move with **↑/↓**, and press **Enter** to switch. **Esc** cancels. Use **Ctrl+U** to clear the filter.

The selection applies to this chat. Start with `/models --save` to make the selection your default for future chats. The picker uses the same choices as `/model --list`, including the live model list when using ChatGPT, Grok, xAI or OpenCode. In a plain or piped terminal, `/models` prints the numbered list instead. You can still use `/model 5` or `/model provider:model`.

**Changing providers sends the existing conversation to the selected provider on the next request.** Start with `/new` to keep that content separate.

## Review and undo file edits

| Command | Action |
| --- | --- |
| `/diff` | Show the most recent turn that changed files, including edits made through code mode. |
| `/undo` | Restore every file in that turn to its previous contents. Remove files created by the turn. |
| `/diff --redo` | Preview the changes you can reapply. |
| `/redo` | Reapply the last undone changes. A new file change clears the redo stack. |

Fullscreen chat shows a numbered diff after a turn edits files. Green rows mark additions and red rows mark deletions. Click a folded file heading or use **Ctrl+O** to expand the latest collapsed panel. Previews are bounded independently of undo history.

These are local commands. They work without Git or a provider. Ben records its direct `write` and `edit` calls, including any successful ones before a script fails. All changes to the same file in one prompt count as a single edit. Bash, external tools and separate worker worktrees are outside this history. Undo leaves any new parent directories in place.

Ben checks the contents and paths of all affected files first. If you have edited a file since, it reports a conflict and leaves the turn intact. You can inspect the difference before deciding how to reconcile the changes. Read-only mode blocks undo and redo. Piped chat requires Full mode for either action.

Ben keeps up to 32 turns or 8 MiB of file snapshots per conversation. A single turn can change up to 128 distinct files within that limit. Saved chats keep the original and updated text in `edits.json` beside the transcript. Treat that directory as private. Use `--no-session` for in-memory history that ends with the chat. `/new` starts a fresh stack, and `/resume` restores the selected conversation’s stack.

## Reference project files

Type `@` at the start of a word, including in a follow-up while Ben works. Try `Review @rdme` to find `README.md`. Matching ignores case and finds letters in order anywhere in the path. Use **↑** and **↓** to choose, then **Tab** or **Enter** to insert the path. **Esc** closes the picker and keeps your text.

You can reference multiple files in a prompt.

```text
Compare @src/api.ts with @"docs/API notes.md"
```

Only the selected paths go into your prompt. Ben can inspect the files through its enabled tools under the usual permissions. The picker scans once per draft, up to 20,000 files or about 4 MiB of paths. It skips protected paths, symlinks and common build and dependency directories. In Git projects it lists tracked files and untracked files that Git allows. Outside Git it recognizes common `.gitignore` patterns.

## Edit a draft

The composer wraps long lines and grows to five rows, then scrolls to keep the cursor visible. This also works for follow-ups while Ben is busy. Wrapping does not add line breaks to your prompt.

| Key | Action |
| --- | --- |
| **Ctrl+G** | Open the draft in your editor. Also works on follow-ups while Ben is busy. |
| **Ctrl+J** or **Alt+Enter** | Insert a newline. **Shift+Enter** also works when your terminal sends a distinct sequence. |
| **↑** / **↓** | Move through wrapped rows. At the edges, browse prompt history. |
| **Ctrl+W** | Delete a word. |
| **Ctrl+U** | Clear text to the left of the cursor. |
| **Ctrl+C** | Clear an idle draft, or stop the running turn. |
| **Ctrl+D** | Exit at the prompt. |

Paste multiline text directly or use **Ctrl+G** for longer prompts. Ben tries `$EDITOR`, then `$VISUAL`, then `vim` or `vi`. Choose an editor that waits until you close the file. Quoted arguments are supported.

```sh
EDITOR=nvim ben
EDITOR="code --wait" ben
```

Save and exit (in Vim, `:wq`) to return to the prompt. Press **Enter** in Ben when ready to send. Exit without saving (`:q!` in Vim) to keep the original draft. Ben passes a private temporary Markdown file to the editor and removes it on return. A failed edit leaves the draft intact. Approval prompts ignore **Ctrl+G**.

## While Ben works

Press **Enter** to queue a follow-up for after the current turn. In fullscreen chat, press **Ctrl+R** instead to steer the running agent. For example, send “Focus on the parser, not the CLI” while a test runs.

| While Ben works | Action |
| --- | --- |
| **Ctrl+R** with an empty draft | Send the most recently queued follow-up as steering. |
| **Ctrl+P** | View pending messages without losing your draft. |
| **↑/↓** in Queue | Select a message. Use **PgUp/PgDn** to read long messages. |
| **Enter** or **Ctrl+R** in Queue | Send the selected follow-up as steering without changing your draft. |
| **Ctrl+X** in Queue | Remove the selected message. |
| **Esc** in Queue | Close the queue without stopping Ben. |

Ben sends steering messages in order before the next model request, after the current batch of tools finishes. Steering doesn’t interrupt a running command. If the turn finishes first, steering runs ahead of regular follow-ups. A temporary **A + Enter** approval ends when Ben takes steering.

Up to 16 messages can wait at once. Slash and shell commands stay in the draft until you submit them at the idle prompt. Approvals have their own input. Stopping a turn clears both kinds of pending messages.

- An animated indicator shows activity and elapsed time. Ben shows **Thinking** when the provider signals a reasoning phase, **Writing** while text streams and the active tool name during execution. Set `BEN_NO_ANIMATION=1` to disable the spinner and shimmering highlights.
- Bash commands appear in compact panels by default. Each panel follows up to 10 lines while the command runs. When it finishes, Ben dims the last three lines and shows a count of older lines. Failures keep a red status. Commands run in order.
- In streaming ChatGPT sessions, Ben requests a public thinking summary. When one arrives, it gets the same rolling view and three-line preview. If the provider only signals a thinking phase, Ben shows the activity indicator. The final answer stays at normal brightness.
- The fullscreen view keeps up to 512 recent message and output blocks. Saved conversation history is separate. Terminal control characters in messages appear as plain text.
- At live output, **Esc** or **Ctrl+C** stops the current turn and drops queued prompts. Completed changes stay on disk.
- `/verbose on` adds tool arguments, successful result previews and detailed panels for file inspections. Fullscreen chat shows subagent groups, commands and thinking summaries even with `/verbose off`. Use `/verbose` to toggle the extra details.
- Use `/sessions` and `/resume` to find and reopen conversations. `/resume` displays earlier prompts and replies. See [Automation and history](automation.md).
- Manage accounts with `/login`, `/login status` and `/logout`. Use `!command` to run a local shell command yourself.

You can try the panels locally without a provider. Enter this command in chat. Press **PgUp** during the loop to look back, then **Esc** to follow it again.

```text
!for i in {1..25}; do echo "Step $i"; sleep 0.2; done
```

Each Bash call inside `/code` also gets its own panel. [Code mode](code-mode.md) keeps its usual approval checks.

With `/verbose on`, parallel file inspections and subagents share the available rows. Results appear as each task finishes. The panels stay in the original request order, so you can see which tasks are still running.

## Expand finished output

After a successful fullscreen turn, Ben folds two or more Bash commands or thinking summaries into one line, such as **▸ 2 Bash commands · 1 thinking block**. Failed commands are counted there too. Click the line or press **Ctrl+O** to reopen the latest group. Individual panels keep their own expand controls. Approvals, other tools and the reply stay visible.

Click a panel heading or its **[N lines collapsed]** label to expand it. Click again to collapse it. **Ctrl+O** toggles the most recent saved panel, even with text in your draft. Set `BEN_NO_MOUSE=1` to leave mouse handling to your terminal.

For older output, use the number printed beside the collapsed count, such as `[15 lines collapsed]  /expand 2`. Ben toggles the saved text in the original conversation without running the command again or contacting the model. In `--inline` mode, Ben prints the full output below the conversation.

| Command | What it shows |
| --- | --- |
| `/expand` | The most recent collapsed panel. |
| `/expand 2` | Panel 2, using the number beside the collapsed count. |
| `/expand list` | Available panel numbers, commands and line counts, newest first. |

Type `/expand ` with a space to choose a panel from the completion menu. Ben keeps the last eight expandable panels in memory. Each tool's usual output limit applies. The saved panels are cleared by `/clear`, `/new`, switching chats with `/resume`, or quitting Ben.

## Task turn limits

Each task gets up to **100 model calls** by default. Change **Max turns** in `/settings` or start Ben with `--max-turns N` (1–200). A response can contain multiple tool calls. Automatic compaction uses one model call. Workers keep their separate five-call cap.

The working status shows `turn 3/100`. During the last five calls Ben reminds the model to finish and verify its work. If the task hits the cap, review the results and type `/continue` in the same chat to grant a fresh task budget, or send a different request. This does not reset cost limits, replay the original request, or carry over one-time tool approvals. Read-only skills stay read-only.

## Read the status bar

The first item shows the approval mode. Press **Shift+Tab** to [switch modes](tools.md#review-an-action) at the prompt or during a turn. Ben shows **auto edits** in amber and **full** in red. Read-only mode stays locked. The model and reasoning effort follow, even while Ben works. `default` means the provider chooses the effort. In fullscreen chat, activity can move to a second line to keep the controls visible. On narrow terminals the approval mode takes priority over optional metrics.

**ctx** shows the last completed request's input and output tokens combined. Use `/context` to check the window or `/compact` to [summarize earlier messages](reliability.md#compact-a-long-chat). **tok/s** measures output tokens per second, including time to first token and excluding local tool execution. A dash means no measurement is available. See [Context, usage and recovery](reliability.md) for context limits, warnings and spending controls.

## Images

At the idle prompt, press **Ctrl+V** to attach an image from the local clipboard without submitting your draft. On macOS, use **Control+V**, not **Command+V**. Ben reads PNG or TIFF and converts TIFF to PNG. On Linux, PNG paste uses `wl-paste` on Wayland or `xclip` on X11. Normal terminal text paste is unchanged. Ben skips clipboard reads over SSH, in demo mode and with `BEN_CLIPBOARD=osc52`.

Click the image count beside **You** at the fullscreen prompt to preview a sent message’s saved attachments, including after resuming. The original file is not needed. Press **Ctrl+P** at the fullscreen prompt to preview queued attachments. **←/→** browse and **Esc** returns to the draft. Kitty and Ghostty preview PNG; iTerm2 and WezTerm use inline images. Other terminals, tmux and screen keep a text indicator. During a turn **Ctrl+P** still opens the follow-up queue. Use `/image clear` to remove pending images.

Use `/image path/to/screenshot.png` before your question or repeat `--image PATH` on the command line. Choose a model that accepts the supplied format. Ben accepts up to four PNG, JPEG, GIF or WebP images totaling 4 MiB per message.

```sh
ben --image screenshot.png -p "What is wrong with this layout?"
```

Ben stores a snapshot with the message and sends it with subsequent history. Use `--no-session` for sensitive images. The overall request size limit still applies.

## Markdown in chat

Fullscreen chat formats your prompts and Ben’s replies. Use a language label on fenced code blocks for syntax highlighting. Use `diff` to highlight added and removed lines.

Set `NO_COLOR=1` to keep the layout without colors. Shell and local script output stay literal. Saved transcripts, redirected output, `-p` and `--json` preserve the original Markdown.

## Copy text and code

In fullscreen chat, drag across text and release the mouse button to copy the selection. Ben holds the visible lines steady while you select, even if a reply is streaming. To use your terminal’s own selection controls, start Ben with `BEN_NO_MOUSE=1 ben`.

Click **⧉** below your message to copy the original prompt, including tabs, line breaks and any skill command you typed. Below Ben’s reply, the same button copies the raw Markdown with its headings, links and code fences.

The dimmed time beside each button shows when you sent the prompt or Ben finished the reply, in local time. **Done in 2s** shows elapsed time from the start of the turn, including tool calls. When space permits, **234 tokens** beside the duration shows the input and output tokens reported so far for this turn, including earlier tool rounds. Ben omits the count if usage is incomplete. Saved times and counts survive `/resume` and `/restart`. Older messages without timing information still have a copy button.

Click **⧉** on a code block’s bottom border to copy just that block, including lines outside the viewport. **Ctrl+Y** copies the latest completed code block, even with the mouse disabled. Both preserve indentation and tabs and omit the fences, colors and line wrapping. Your draft stays in place. To try both actions offline, run `ben --demo` and type `code`.

Copy buttons match the dimmed completion text and turn cyan on hover in color terminals that report pointer movement. Ben shows **Copy** in place of **⧉** on the Linux console and in non-UTF-8 locales. If the icon appears as an empty box, run `BEN_NO_ICONS=1 ben` to use text labels.

Ben uses `pbcopy` on macOS and looks for `wl-copy`, `xclip` or `xsel` on Linux. Over SSH or when a local helper is unavailable, Ben sends a clipboard request to the terminal using OSC 52. This requires terminal support and accepts up to 72 KiB per copy. The terminal may ask for permission or ignore the request. Set `BEN_CLIPBOARD=osc52` to always use this method.

[All guides](README.md)
