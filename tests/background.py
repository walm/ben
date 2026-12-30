"""Exercise background Bash and the help overlay in an isolated terminal."""

import os
from pathlib import Path
import shutil
import subprocess
import time
import unittest

import fullscreen
import terminal


class BackgroundInputTest(unittest.TestCase):
    def test_piped_input_cannot_leave_unmanaged_jobs(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", "--yes", read_only=False)
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        result = subprocess.run(**fixture, input="/bg echo unexpected > invoked\n/q\n",
                                capture_output=True, text=True, timeout=5, check=True)
        self.assertIn("fullscreen", result.stdout + result.stderr)
        self.assertFalse((Path(fixture["cwd"]) / "invoked").exists())


@unittest.skipUnless(shutil.which("tmux"), "requires tmux")
class BackgroundTest(unittest.TestCase):
    # Reuse the isolated screen harness without inheriting its test cases.
    tmux = fullscreen.FullscreenTest.tmux
    flags = fullscreen.FullscreenTest.flags
    start = fullscreen.FullscreenTest.start
    send = fullscreen.FullscreenTest.send
    wait = fullscreen.FullscreenTest.wait
    quit = fullscreen.FullscreenTest.quit

    def chat(self, *args, read_only=False):
        fixture = terminal.TerminalTest.fixture(
            self, "--no-session", *args, read_only=read_only, parts=("Foreground replied.",))
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        self.start(fixture)

    def assert_reaped(self, pids):
        # Probe existence without signalling any process. A descendant can
        # take a moment longer than its direct parent to disappear.
        until = time.monotonic() + 2
        for pid in pids:
            while True:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                if time.monotonic() >= until:
                    self.fail(f"Background process {pid} survived")
                time.sleep(.025)

    def test_ctrl_x_stops_only_selected_process_group_and_quit_reaps_rest(self):
        self.chat()
        (self.root / "watch").write_text(
            '/bin/sleep 20 &\necho "$$ $!" > "$1.pids"\necho "$1 online"\nwait\n')
        pids = {}
        for name in ("alpha", "beta"):
            self.send(f"/bg bash watch {name}\r")
            self.wait(f"{name} online", "Ctrl+X stop")
            pids[name] = list(map(int, (self.root / f"{name}.pids").read_text().split()))
            self.assertEqual(len(pids[name]), 2)

        self.send("draft\x1b[A")
        self.wait("draft", "alpha online", absent=("beta online",))
        self.send("\x18")
        self.wait("Stopped", "draft", "alpha online")
        self.assert_reaped(pids["alpha"])
        for pid in pids["beta"]:
            os.kill(pid, 0)
        self.send("\x15")
        self.quit()
        self.assert_reaped(pids["beta"])

    def test_live_output_while_editing_and_submitting_a_prompt(self):
        self.chat()
        # Keep test markers out of the command echoed into the transcript.
        (self.root / "log").write_text(
            "echo 'begin stdout'\n"
            "for i in {1..500}; do [ -f release ] && break; /bin/sleep .02; done\n"
            "echo 'next stderr' >&2\n"
            "for i in {1..500}; do [ -f finish ] && break; /bin/sleep .02; done\n"
            "echo 'end stdout'\n")
        self.send("/bg bash log\r")
        self.wait("begin stdout", "Ctrl+X")
        self.send("my followup")
        self.wait("my followup")
        (self.root / "release").touch()
        self.wait("my followup", "next stderr")
        self.send("\r")
        self.wait("Foreground replied.", "tok/s")
        (self.root / "finish").touch()
        self.wait("Foreground replied.", "Done in", "end stdout")
        self.quit()

    def test_failure_retains_sanitized_output(self):
        self.chat()
        (self.root / "fail").write_text("printf '\\033[2Jfailed-check\\n' >&2\nexit 7\n")
        self.send("/bg bash fail\r")
        self.wait("Exit 7", "�[2Jfailed-check")
        self.send("\x14")
        self.wait("fixture-model", absent=("failed-check",))
        self.send("\x14")
        self.wait("failed-check", "Exit 7")
        self.quit()

    def test_worker_drains_noisy_command_while_help_owns_the_screen(self):
        self.chat()
        (self.root / "noisy").write_text(
            "echo 'ready for help'\n"
            "for i in {1..500}; do [ -f release ] && break; /bin/sleep .02; done\n"
            # More than a pipe buffer or the foreground Bash output limit.
            "printf '%0256d\\n' {1..5000}\n"
            "echo 'final report'\n: > produced\n")
        self.send("/bg bash noisy\r")
        self.wait("ready for help")
        self.send("/h\r")
        self.wait("Ben help")
        (self.root / "release").touch()
        deadline = time.monotonic() + 5
        while not (self.root / "produced").exists():
            if time.monotonic() >= deadline:
                self.fail("Background writer stalled while the help pane was open")
            time.sleep(.025)
        self.send("q")
        self.wait("final report", "Done in", absent=("Ben help",))
        self.send("\x1b[5~" * 24)
        self.wait("earlier output omitted", absent=("ready for help", "final report"))
        self.quit()

    def test_read_only_blocks_background_bash(self):
        self.chat(read_only=True)
        self.send("/bg echo unexpected > invoked\r")
        self.wait("Shell disabled in read-only mode.")
        self.quit()

    def test_demo_blocks_background_bash(self):
        self.start()
        self.send("/bg echo unexpected > invoked\r")
        self.wait("Unavailable in demo mode")
        self.quit()

    def test_hook_vetoes_background_bash(self):
        self.chat("--pre-bash-hook", "/usr/bin/false")
        self.send("/bg echo unexpected > invoked\r")
        self.wait("hook")
        self.quit()

    def test_floating_help_scrolls_and_leaves_no_transcript_entry(self):
        self.start(color=False)
        self.send("chat\r")
        before = self.wait("Offline preview", "tok/s")
        self.send("/help\r")
        self.wait("Ben help", "Esc close", "/help")
        self.send("\x1b[F")
        self.wait("Ben help", "Shortcuts", "Ctrl+X")
        self.send("\x1b")
        after = self.wait("Offline preview", "tok/s", absent=("Ben help", "Shortcuts"))
        self.assertEqual(before, after)
        self.send("/h\r")
        self.wait("Ben help")
        self.tmux("resize-window", "-x", "54", "-y", "14")
        self.wait("Ben help", "Esc close")
        self.send("q")
        self.wait("fake", absent=("Ben help", "Shortcuts"))
        self.quit()


if __name__ == "__main__":
    unittest.main()
