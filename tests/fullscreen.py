"""Exercise the actual terminal grid with python3 tests/fullscreen.py and tmux."""

from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest

import terminal


class DemoTest(unittest.TestCase):
    def test_piped_demo_stays_offline_and_cannot_run_real_commands(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run(
                [terminal.BEN, "--demo"], cwd=home, env=dict(HOME=home, PATH=home),
                input="!echo executed > invoked\n/model real\nchat\n/q\n",
                capture_output=True, text=True, timeout=5, check=True,
            )
            output = result.stdout + result.stderr
            self.assertEqual(output.count("Unavailable in demo mode"), 2, output)
            self.assertIn("Demo complete.", output)
            self.assertNotIn("\x1b", output)
            self.assertEqual(list(Path(home).iterdir()), [])


@unittest.skipUnless(shutil.which("tmux"), "requires tmux")
class FullscreenTest(unittest.TestCase):
    def tmux(self, *args, check=True):
        return subprocess.run(
            ["tmux", "-u", "-L", self.server, "-f", "/dev/null", *args],
            text=True, capture_output=True, timeout=5, check=check,
        ).stdout

    def start(self, fixture=None, *, color=True):
        if fixture is None:
            # The demo gets no account and no access to the user's commands.
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            for name in ("curl", "blood"):
                sentinel = Path(temp.name) / name
                sentinel.write_text("#!/bin/sh\necho invoked > invoked\nexit 1\n")
                sentinel.chmod(0o700)
            fixture = dict(args=[terminal.BEN, "--demo"], cwd=temp.name,
                           env=dict(HOME=temp.name, PATH=temp.name, TERM="xterm-256color"))
            if not color:
                fixture["env"]["NO_COLOR"] = "1"
        self.root = Path(fixture["cwd"])
        self.server = "ben-" + self.root.name

        # Keep a shell alive after Ben exits so cleanup is observable.
        command = shlex.join(["env", "-i", *(f"{k}={v}" for k, v in fixture["env"].items()),
                              *map(str, fixture["args"])])
        script = ('echo original-screen; state=$(stty -g); ' + command +
                  '; echo "exit-code $?"; [ "$state" = "$(stty -g)" ] && echo restored; sleep 15')
        self.tmux("new-session", "-d", "-x", "110", "-y", "35", "-c", fixture["cwd"],
                  "/bin/sh", "-c", script)
        self.addCleanup(self.tmux, "kill-server", check=False)
        self.wait("Ben", "Tasks - Settings - Help", "fake" if "--demo" in fixture["args"] else "fixture-model")
        self.assertEqual(self.flags("alternate_on", "bracket_paste_flag"), "11")

    def flags(self, *names):
        return self.tmux("display-message", "-p", "".join("#{" + n + "}" for n in names)).strip()

    def send(self, keys):
        self.tmux("send-keys", "-l", keys)

    def wait(self, *present, absent=()):
        deadline = time.monotonic() + 6
        while True:
            view = self.tmux("capture-pane", "-p")
            if all(word in view for word in present) and not any(word in view for word in absent):
                return view
            if time.monotonic() >= deadline:
                self.fail(f"Expected {present!r} without {absent!r} in\n{view}")
            time.sleep(.025)

    def quit(self):
        self.send("/q\r")
        self.wait("original-screen", "exit-code 0", "restored")
        self.assertEqual(self.flags("alternate_on", "bracket_paste_flag", "mouse_standard_flag",
                                    "mouse_sgr_flag", "cursor_flag"), "00001")
        self.assertFalse((self.root / "invoked").exists())
        self.assertFalse((self.root / ".ben").exists())

    @unittest.skipUnless(Path("/usr/bin/git").exists(), "requires system Git")
    def test_git_header_refreshes_at_prompt(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", color=True)
        root = Path(fixture["cwd"])
        def git(*args):
            subprocess.run(["/usr/bin/git", *args], cwd=root, check=True, capture_output=True,
                           env=dict(HOME=str(root), PATH="/usr/bin:/bin"))
        git("init", "-q")
        git("symbolic-ref", "HEAD", "refs/heads/feature/ui-settings")
        git("add", "curl")
        (root / "curl").write_text("changed")
        (root / "new").write_text("new")
        self.start(fixture)
        self.wait("(feature/ui-settings =1!1?1)", "Tasks - Settings - Help")
        git("add", "curl", "new")
        self.send("/context\r")
        self.wait("(feature/ui-settings =2)", absent=("!1?1",))
        self.quit()

    def test_header_text_controls_without_icons(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session")
        fixture["env"]["BEN_NO_ICONS"] = "1"
        self.start(fixture)
        header = self.wait("Tasks - Settings - Help", absent=("❔", "⚙")).splitlines()[0]
        for label, pane in [("Settings", "Save to"), ("Help", "Ben help")]:
            col = header.index(label) + 1
            self.send(f"\x1b[<0;{col};1M\x1b[<0;{col};1m")
            self.wait(pane)
            self.send("\x1b")
            self.wait("Tasks - Settings - Help", absent=(pane,))
        self.quit()

    def test_settings_preview_cancel_and_apply(self):
        self.start()
        self.send("/settings\r")
        self.wait("Settings", "Classic", "Effort", "Session")
        self.send("\x1b[C")
        self.wait("Blood")
        self.assertIn("48;5;125", self.tmux("capture-pane", "-ep"))
        self.send("\x1b")
        self.wait("fake · default", absent=("Save to",))
        self.assertNotIn("48;5;125", self.tmux("capture-pane", "-ep"))
        self.send("/settings\r")
        self.wait("Classic")
        self.send(" j \t")
        self.wait("Blood", "low", "Session")
        self.send("\r")
        self.wait("fake · low", absent=("Save to",))
        self.assertIn("48;5;125", self.tmux("capture-pane", "-ep"))
        self.quit()

    def test_settings_save_project_and_global(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session")
        fixture["args"].remove("--no-config")
        self.start(fixture)
        self.send("/settings\r")
        self.wait("Classic")
        self.send("j \t")
        self.wait("Project", "low")
        self.send("\r")
        self.wait("fixture-model · low", "Project settings saved")
        self.send("/settings\r")
        self.wait("Classic")
        self.send(" \t\t")
        self.wait("Blood", "Global")
        self.send("\r")
        self.wait("Global settings saved")
        self.assertEqual(len(list((self.root / ".ben/projects").glob("*.json"))), 1)
        self.assertTrue((self.root / ".ben/settings.json").exists())
        self.send("/q\r")
        self.wait("exit-code 0", "restored")

    def test_turn_counter_and_explicit_continuation(self):
        import json
        fixture = terminal.TerminalTest.fixture(self, "--no-session", "--no-stream", "--max-turns", "1", read_only=False)
        root = Path(fixture["cwd"])
        tool = dict(id="one", type="function", function=dict(name="list", arguments='{"path":"."}'))
        first = dict(role="assistant", content="", tool_calls=[tool])
        last = dict(role="assistant", content="Continued successfully")
        def reply(message):
            return shlex.quote(json.dumps(dict(choices=[dict(message=message, finish_reason="tool_calls" if "tool_calls" in message else "stop")])) + "\n200")
        (root / "curl").write_text('#!/bin/sh\n/bin/cat >> requests\n/bin/sleep 0.4\n'
                                   f'if [ -e called ]; then printf %s {reply(last)}; '
                                   f'else : > called; printf %s {reply(first)}; fi\n')
        self.start(fixture)
        self.send("/review inspect\r")
        self.wait("turn 1/1", "read only")
        self.wait("Turn limit reached", "/continue", "tok/s")
        self.assertIn("Final model call", (root / "requests").read_text())
        self.send("/continue\r")
        self.wait("turn 1/1", "read only")
        self.wait("Continued successfully", "tok/s")
        requests = (root / "requests").read_text()
        self.assertEqual(requests.count("data-binary ="), 2)
        self.assertIn("Continue the interrupted task", requests)
        self.send("/continue\r")
        self.wait("Use /continue after")
        self.quit()

    def ticks(self):
        """Screen rows of the timeline, as (row number, styled margin)."""
        rows = self.tmux("capture-pane", "-ep").splitlines()
        # Two ticks share a row, a box line and an underline.
        return [(y, row[:90]) for y, row in enumerate(rows, 1)
                if re.match(r" (?:\x1b\[[0-9;:]*m)+─", row)]

    def wait_ticks(self, check):
        deadline = time.monotonic() + 6
        while not check(self.ticks()):
            if time.monotonic() >= deadline:
                self.fail(repr(self.ticks()))
            time.sleep(.025)
        return self.ticks()

    @staticmethod
    def marked(ticks):
        return any("8;5;6m" in row for _, row in ticks)

    def test_timeline_hover_bookmark_and_resume(self):
        fixture = terminal.TerminalTest.fixture(self, color=True, parts=('short reply',))
        self.start(fixture)
        for prompt in ('before', 'after'):
            self.send(prompt + '\r')
            self.wait(prompt, 'short reply', 'tok/s')
        self.send('draft')
        self.wait('draft')
        y = self.wait_ticks(lambda t: len(t) == 2)[0][0]
        # The right half of a row reaches its lower tick.
        self.send(f'\x1b[<35;4;{y}M')
        self.wait('History', 'Message 2 of 4', 'short reply')
        self.send(f'\x1b[<35;2;{y}M')
        self.wait('History', 'Message 1 of 4', 'before')
        self.send(f'\x1b[<2;2;{y}M\x1b[<2;2;{y}m')
        self.wait('Bookmark added', 'Bookmarked')
        self.wait_ticks(self.marked)
        self.send('\x1b[<35;50;5M')
        self.wait('draft', absent=('History',))
        self.send('\x15/resume\r')
        self.wait('Resumed 4 messages')
        self.wait_ticks(self.marked)
        self.send('saved draft\x0c')
        self.wait('Message 4 of 4')
        self.send('p')
        self.wait('Message 1 of 4', 'Bookmarked')
        self.send('b')
        self.wait('Bookmark removed', absent=('Bookmarked',))
        self.wait_ticks(lambda t: not self.marked(t))
        self.send('\r')
        self.wait('saved draft', absent=('History',))
        self.send('\x15/q\r')
        self.wait('exit-code 0', 'restored')

    def test_demo_timeline(self):
        self.start()
        self.send('timeline\r')
        self.wait('Demo complete.', 'Context compacted')
        ticks = self.wait_ticks(lambda t: len(t) == 10)
        # The error is message 9, the upper tick of the fifth row.
        y, row = ticks[4]
        self.assertIn('38;5;1m', row)
        self.assertIn('58;5;3m', ticks[8][1])
        self.send(f'\x1b[<35;2;{y}M')
        self.wait('History', 'Error', '│ Simulated connection failure', 'Message 9 of 19')
        self.send(f'\x1b[<0;2;{y}M\x1b[<0;2;{y}m')
        self.wait('! Error  Simulated connection failure', absent=('History',))
        self.send('\x0b')
        self.wait('Bookmark added')
        self.wait_ticks(self.marked)
        self.send('\x0c')
        self.wait('Bookmarked', 'Message 9 of 19')
        self.send('b')
        self.wait('Bookmark removed')
        self.wait_ticks(lambda t: not self.marked(t))
        self.send('\x1b')
        self.wait('Ask Ben anything', absent=('History',))
        self.quit()

    def test_scroll_to_bottom_button(self):
        self.start()
        self.send('long\r')
        self.wait('Demo complete.', absent=('Scroll to bottom',))
        self.send('draft')
        self.send('\x1b[<64;50;5M' * 3)
        view = self.wait('↓ Scroll to bottom', 'draft', absent=('Demo complete.',)).splitlines()
        y, row = next((y, row) for y, row in enumerate(view, 1) if 'Scroll to bottom' in row)
        x = row.index('Scroll') + 1
        # Centered on the composer's top edge.
        self.assertLessEqual(abs(row.index('↓') - 1 - (len(row) - row.index('bottom') - 7)), 1)
        self.assertIn('draft', view[y])
        self.send(f'\x1b[<0;{x};{y}M\x1b[<0;{x};{y}m')
        self.wait('Demo complete.', 'draft', absent=('Scroll to bottom',))
        self.send('\x15')
        self.quit()

    def test_timeline_follows_scrolling(self):
        def lit(ticks):
            return [i for i, (_, row) in enumerate(ticks) if '8;5;252m' in row]
        self.start()
        self.send('timeline\r')
        self.wait('Demo complete.')
        ticks = self.wait_ticks(lambda t: len(t) == 10 and 9 in lit(t))
        self.assertNotIn(0, lit(ticks))
        self.send('\x1b[<64;50;5M' * 60)
        self.wait_ticks(lambda t: 0 in lit(t) and 9 not in lit(t))
        self.send('\x1b[<65;50;5M' * 60)
        self.wait_ticks(lambda t: 9 in lit(t) and 0 not in lit(t))
        # More messages than fit. Browse away, then scroll the chat to resync.
        self.send('timeline\r')
        self.wait('↑', 'Context compacted', 'ctx 68', absent=('↓',))
        y = self.wait_ticks(lambda t: len(t) == 10)[0][0]
        self.send(f'\x1b[<64;2;{y}M' * 12)
        self.wait('↓', absent=('↑',))
        self.send('\x1b[<64;50;5M')
        self.wait('↑')
        self.wait_ticks(lit)
        self.quit()

    def test_inline_diff_and_history(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", "--yes", "--code-mode", read_only=False, color=True)
        (Path(fixture["cwd"]) / "file.js").write_text("let x = 1;\n")
        self.start(fixture)
        self.send('/code await tools.write({path:"file.js",content:"let x = 2;\\n"})\r')
        self.wait("Updated file.js +1 -1", "1 - let x = 1;", "1 + let x = 2;")
        self.send("/diff\r")
        self.wait("Last file changes", "Updated file.js +1 -1")
        self.send('/code await tools.write({path:"large",content:"abc\\n".repeat(16)})\r')
        self.wait("Created large +16", "/expand", absent=("16 + abc",))
        self.send("\x0f")
        self.wait("16 + abc")
        self.quit()

    def test_default_chat_streams_markdown_and_restores_terminal(self):
        self.start(terminal.TerminalTest.fixture(self, "--no-session", color=True))
        self.send("hello\r")
        view = self.wait("Last line", "tok/s")
        self.assertEqual(view.count("Some important text"), 1)
        self.assertIn("**literal**", view)
        self.assertNotIn("## Release", view)
        self.send("/clear\r")
        self.wait("fixture-model", absent=("Last line",))
        self.quit()

    def test_external_editor_and_model_picker_restore_the_chat(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", parts=("prior answer",))
        # Simulate a terminal editor that takes over the alternate screen.
        editor = Path(fixture["cwd"]) / "editor"
        editor.write_text("#!/bin/sh\nprintf '\\033[?1049heditor active\\033[?1049l'\n"
                          'echo "edited draft" > "$1"\n')
        editor.chmod(0o700)
        fixture["env"]["EDITOR"] = str(editor)
        self.start(fixture)
        self.send("question\r")
        self.wait("prior answer", "tok/s")
        self.send("original draft\x07")
        self.wait("prior answer", "edited draft", absent=("editor active", "original draft"))
        self.assertEqual(self.flags("alternate_on", "bracket_paste_flag"), "11")
        self.send("\x15/models\r")
        self.wait("Select model", "Esc cancel")
        self.send("\x1b")
        self.wait("prior answer", "fixture-model", absent=("Select model",))
        self.quit()

    def test_turn_activity_folds_only_after_reply_and_reopens_in_place(self):
        self.start(color=False)
        self.send("tour\r")
        self.wait("Summarize the results.", "test 16 passed", "Inspect parser")
        label = "1 Bash command · 1 thinking block"
        view = self.wait("▸ " + label, "Demo complete.", "Review tests", "tok/s",
                         absent=("test 16 passed", "Summarize the results."))
        self.assertEqual(view.count(label), 1)
        self.send("draft\x0f")
        opened = self.wait("▾ " + label, "draft", "test 16 passed", "Summarize the results.")
        y = next(i for i, row in enumerate(opened.splitlines(), 1) if label in row)
        self.send(f"\x1b[<0;5;{y}M\x1b[<0;5;{y}m")
        self.wait("▸ " + label, "draft", "Demo complete.", absent=("test 16 passed",))
        self.send("\x15")
        self.quit()

    def test_toggle_in_place_by_keyboard_and_mouse_without_losing_draft(self):
        self.start()
        self.send("command\r")
        self.wait("Demo complete.", "tok/s", "test 16 passed", "[13 lines collapsed]")
        self.send("preserved draft")
        view = self.wait("preserved draft", absent=("test 1 passed",))
        header = next(i for i, line in enumerate(view.splitlines()) if "[13 lines collapsed]" in line) - 1
        self.assertIn("blood test", view.splitlines()[header])
        self.send("\x0f")
        opened = self.wait("[16 lines expanded]", "test 1 passed", "Demo complete.", "preserved draft")
        self.assertIn("blood test", opened.splitlines()[header])
        self.assertEqual(opened.count("test 16 passed"), 1)
        self.assertLess(opened.index("test 16 passed"), opened.index("Demo complete."))

        # A click toggles once. A drag on this row selects text instead.
        self.assertEqual(self.flags("mouse_sgr_flag"), "1")
        y = header + 2
        self.send(f"\x1b[<0;5;{y}M\x1b[<0;5;{y}m")
        closed = self.wait("lines collapsed", "preserved draft", absent=("test 1 passed",))
        self.assertIn("blood test", closed.splitlines()[header])
        self.assertEqual(closed.count("Demo complete."), 1)
        self.send("\x15")
        self.quit()

    def test_demo_code_reflows_reply_and_code_copy_buttons(self):
        self.start()
        self.send("code\r")
        for width in (110, 50):
            self.tmux("resize-window", "-x", str(width), "-y", "35")
            view = self.wait("✦ Ben", "╭─ json", "╭─ ts", "╰─  ⧉", "Demo complete.",
                             "Done in", "Tasks", "Help", absent=("Ctrl+Y copy code",))
            self.assertEqual(view.count("⧉"), 4)
            self.assertEqual(view.count("╰─  ⧉"), 2)
            self.assertRegex(view, r"❯ You *\n  code *\n  ⧉  \d\d:\d\d\n")
            self.assertRegex(view, r"Demo complete\.\n  ⧉  \d\d:\d\d +· +Done in \d+(?:\.\d)?s")
        self.assertEqual(self.flags("mouse_all_flag", "mouse_sgr_flag"), "11")
        self.quit()
        self.assertEqual(self.flags("mouse_button_flag", "mouse_all_flag"), "00")

    def test_minimal_header_and_help_preserve_the_draft(self):
        self.start(color=False)
        self.send("command\r")
        self.wait("Demo complete.", "tok/s")
        self.send("my draft")
        view = self.wait("my draft")
        header = view.splitlines()[0]
        self.assertIn("Tasks - Settings - Help", header)
        settings_x = header.index("Settings") + 1
        self.send(f"\x1b[<0;{settings_x};1M\x1b[<0;{settings_x};1m")
        self.wait("Save to", "Classic")
        self.send("j \r")
        self.wait("my draft", "fake · low", absent=("Save to",))
        self.send("!")
        view = self.wait("my draft!", absent=("Settings applied",))
        for hint in ("Ctrl+O toggle", "PgUp/Dn scroll", "/h help", "Ctrl+T Tasks"):
            self.assertNotIn(hint, view)
        x = header.index("Help") + 1
        self.send(f"\x1b[<0;{x};1M\x1b[<0;{x};1m")
        self.wait("Ben help", "Esc close")
        self.send("\x1b[200~ignored\x1b[201~\x1bOP")
        self.assertEqual(self.wait("my draft", absent=("Ben help",)), view)
        self.send("\x1b[11~")
        self.wait("Ben help")
        self.send("\x1b")
        self.wait("my draft", absent=("Ben help",))
        self.send("\x15")
        self.quit()

    def test_composer_wraps_scrolls_and_edits_visual_rows(self):
        self.start(color=False)
        self.tmux("resize-window", "-x", "40", "-y", "20")
        self.send("a" * 37 + "tail")
        self.wait("a" * 37, "│ tail")
        self.send("\x1b\rthree\x1b[13;2ufour\x1b\rfive\x1b\rsix")
        self.wait("│ tail", "│ three", "│ four", "│ five", "│ six", absent=("a" * 37,))
        self.send("\x1b[A!")
        self.wait("│ fiv!e", "│ six")
        self.send("\x01")
        self.wait("a" * 37, "│ tail", "│ fiv!e", absent=("│ six",))
        self.tmux("resize-window", "-x", "60", "-y", "20")
        self.wait("a" * 37 + "tail", "│ three", "│ six")
        self.send("\x05\x15")
        self.quit()

    def test_scroll_and_resize_while_editing(self):
        self.start(color=False)
        self.send("long\r")
        self.wait("Line 80", "Demo complete.", "tok/s")
        self.send("keep this")
        self.wait("keep this", "Line 80")
        cursor = self.flags("cursor_y")
        self.send("\x1b[<64;5;10M")
        self.wait("keep this", absent=("Demo complete.",))
        self.send("\x1b[5~" * 4)
        self.wait("keep this", "Line 1 of", absent=("Line 80",))
        self.assertEqual(self.flags("cursor_y"), cursor)
        self.send("\x1b[6~" * 4)
        self.wait("keep this", "Line 80")
        self.tmux("resize-window", "-x", "42", "-y", "10")
        small = self.wait("keep this", "fake", "Demo complete.")
        self.assertEqual(len(small.splitlines()), 10)
        self.tmux("resize-window", "-x", "110", "-y", "35")
        self.wait("keep this", "Line 80", "fake")
        self.send("\x15")
        self.quit()

    def test_thinking_summary_is_still_addressable_after_another_turn(self):
        self.start()
        self.send("think\r")
        self.wait("Summarize the results.", "Demo complete.", "tok/s", absent=("Review the test plan.",))
        self.send("command\r")
        # Slash commands can only run once the editor has the keyboard back.
        self.wait("test 16 passed", "13 lines collapsed", "tok/s")
        self.send("/expand 1\r")
        opened = self.wait("Review the test plan.", "test 16 passed", absent=("test 1 passed",))
        self.assertLess(opened.index("Review the test plan."), opened.index("test 16 passed"))
        self.quit()

    def test_sidebar_switches_between_subagent_outputs(self):
        self.start()
        self.send("tasks\r")
        self.wait("Demo complete.", "tok/s", "Inspect parser", "Review tests",
                  absent=("16 cases checked", "Checked token boundaries"))
        self.send("draft\x14")
        self.wait("draft", "subagent · Inspect parser", "16 cases checked")
        self.send("\x1b[A")
        self.wait("draft", "Checked token boundaries", absent=("16 cases checked",))
        self.send("\x1b")
        self.wait("draft", absent=("subagent · Inspect parser", "Checked token boundaries"))
        self.send("\x15")
        self.quit()

    def test_live_followup_keeps_its_five_row_window_when_command_finishes(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", read_only=False)
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        self.start(fixture)
        self.send("!for i in {1..300}; do [ -f release ] && break; /bin/sleep .02; done\r")
        self.wait("Running…")
        self.send("\x1b[200~hidden-oldest\nsecond\nthird\nfourth\n" + "w" * 107 + "last\x1b[201~")
        self.wait("Running…", "│ second", "│ third", "│ fourth", "w" * 107, "│ last",
                  absent=("hidden-oldest",))
        self.send("\x1b[A!")
        self.wait("│ wwww!", "│ wlast")
        (self.root / "release").touch()
        self.wait("Done in", "tok/s", "│ wwww!", "│ wlast")
        self.send("\x05\x15")
        self.quit()

    def test_sidebar_keeps_scroll_position_and_draft_as_live_command_finishes(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", read_only=False)
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        self.start(fixture)
        # Keep the command alive until we have scrolled its preview.
        self.send("!printf 'step-%02d\\n' {1..32}; "
                  "for i in {1..250}; do [ -f release ] && break; /bin/sleep .02; done\r")
        self.wait("Running…", "step-32")
        self.send("meeting notes\x14")
        self.wait("meeting notes", "bash · printf", absent=("step-01",))
        self.send("\x1b[5~")
        self.wait("step-01", "Running…")
        (self.root / "release").touch()
        self.wait("step-01", "Done in", "meeting notes", "tok/s")
        self.send("\x1b")
        self.wait("meeting notes", "step-32", absent=("bash · printf", "step-01"))
        self.send("\x15")
        self.quit()

    def test_approval_is_mocked_and_scoped_to_one_prompt(self):
        self.start()
        self.send("approvals\r")
        self.wait("Allow? [y/a/N]", "blood check", "Allow all for this prompt")
        self.send("A\r")
        self.wait("Demo complete.", "tok/s", "▸ 2 Bash commands", "Allowed all for this prompt",
                  absent=("Allow? [y/a/N]", "test 16 passed"))
        self.send("approve\r")
        self.wait("Allow? [y/a/N]", "blood test")
        # A pasted letter must not approve this turn.
        self.send("\x1b[200~A\x1b[201~\r")
        self.wait("Approval declined.", "tok/s", absent=("Allow? [y/a/N]",))
        self.quit()

    def test_hidden_request_cannot_be_approved(self):
        self.start()
        self.send("approve\r")
        self.wait("Allow? [y/a/N]", "blood test")
        self.tmux("resize-window", "-x", "80", "-y", "5")
        self.wait("Resize to review")
        self.send("a\r")
        time.sleep(.15)
        self.tmux("resize-window", "-x", "100", "-y", "25")
        self.wait("Allow? [y/a/N]", "blood test", absent=("Allowed all",))
        self.send("\r")
        self.wait("Approval declined.", "tok/s")
        self.quit()


if __name__ == "__main__":
    unittest.main()
