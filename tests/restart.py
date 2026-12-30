"""Exercise /restart in an isolated terminal with a local, offline provider."""

import json
import os
from pathlib import Path
import shlex
import shutil
import time
import unittest

import background
import terminal


@unittest.skipUnless(shutil.which("tmux"), "requires tmux")
class RestartTest(unittest.TestCase):
    tmux = background.BackgroundTest.tmux
    flags = background.BackgroundTest.flags
    start = background.BackgroundTest.start
    send = background.BackgroundTest.send
    wait = background.BackgroundTest.wait
    assert_reaped = background.BackgroundTest.assert_reaped

    def chat(self, *args, read_only=True, install=False):
        fixture = terminal.TerminalTest.fixture(
            self, "--no-stream", *args, parts=("Fixture answered.",), read_only=read_only)
        root = Path(fixture["cwd"])
        if not read_only:
            fixture["env"]["PATH"] += ":/bin:/usr/bin"
        if install:
            self.executable = root / "local ben"
            shutil.copy(terminal.BEN, self.executable)
            launcher = root / "launch"
            launcher.write_text('#!/bin/sh\necho "$$" > original.pid\nexec "$HOME/local ben" "$@"\n')
            launcher.chmod(0o700)
            fixture["args"][0] = launcher
        curl = root / "curl"
        curl.write_text(curl.read_text().replace("#!/bin/sh\n", "#!/bin/sh\necho call >> requests\n"))
        self.start(fixture)
        self.panes = self.tmux("list-panes", "-a", "-F", "#{pane_id}")
        self.send("first question\r")
        self.wait("Fixture answered.", "tok/s")

    def resumed(self):
        view = self.wait("Resumed 2 messages", "first question", "Fixture answered.", "fixture-model",
                         absent=("/restart",))
        self.assertEqual(view.count("first question"), 1)
        self.assertEqual(view.count("Fixture answered."), 1)
        self.assertEqual((self.root / "requests").read_text().splitlines(), ["call"])
        self.assertEqual(self.panes, self.tmux("list-panes", "-a", "-F", "#{pane_id}"))
        self.assertEqual(self.flags("alternate_on", "bracket_paste_flag"), "11")
        return view

    def quit(self):
        self.send("/q\r")
        self.wait("original-screen", "exit-code 0", "restored")
        self.assertEqual(self.flags("alternate_on", "bracket_paste_flag", "mouse_all_flag",
                                    "mouse_sgr_flag", "cursor_flag"), "00001")

    def test_picks_up_replaced_executable_and_reopens_exact_chat_with_flags(self):
        self.chat("--system-prompt", "Keep this argument intact.", install=True)
        transcript, = self.root.rglob("transcript.json")
        # A concurrent terminal saved another chat. Resuming "latest" is wrong.
        other = transcript.parents[1] / "other" / "transcript.json"
        other.parent.mkdir()
        other.write_text(json.dumps([dict(role="user", content="wrong chat")]))
        os.utime(other, (time.time() + 60,) * 2)

        # Replace only the private copy. Record one real launch, then hand the
        # terminal to the test binary with the arguments Ben supplied.
        new = self.root / "replacement"
        new.write_text('#!/bin/sh\necho "$$" >> restarted.pid\nprintf "%s\\n" "$@" >> argv\n'
                       f'exec {shlex.quote(str(terminal.BEN))} "$@"\n')
        new.chmod(0o700)
        new.replace(self.executable)
        self.send("/restart\r")
        view = self.resumed()
        self.assertNotIn("wrong chat", view)
        self.assertIn("read only", view)
        self.assertEqual((self.root / "original.pid").read_text(),
                         (self.root / "restarted.pid").read_text())
        args = (self.root / "argv").read_text().splitlines()
        for flag in ("--no-config", "--no-stream", "Keep this argument intact."):
            self.assertEqual(args.count(flag), 1, args)
        self.send("follow up\r")
        self.wait("follow up", "ctx 234", "tok/s")
        self.quit()
        self.assertEqual([msg["content"] for msg in json.loads(transcript.read_text())],
                         ["first question", "Fixture answered.", "follow up", "Fixture answered."])
        self.assertEqual((self.root / "requests").read_text().splitlines(), ["call", "call"])

    def test_running_jobs_survive_default_cancel_and_stop_on_confirmation(self):
        self.chat(read_only=False)
        self.send("\x1b[Z")
        self.wait("auto edits")
        (self.root / "watch").write_text(
            '/bin/sleep 20 &\necho "$$ $!" > pids\necho "job online"\nwait\n')
        self.send("/bg bash watch\r")
        self.wait("job online", "Ctrl+X stop")
        pids = list(map(int, (self.root / "pids").read_text().split()))
        self.assertEqual(len(pids), 2)
        self.send("/restart\r")
        self.wait("Stop", "and restart? [y/N]")
        self.send("\r")
        self.wait("Restart cancelled", "job online", "Ctrl+X stop")
        for pid in pids:
            os.kill(pid, 0)
        self.send("/restart\r")
        self.wait("Stop", "and restart? [y/N]")
        self.send("y\r")
        self.assertIn("auto edits", self.resumed())
        self.assert_reaped(pids)
        self.quit()

    def test_ephemeral_chat_stays_open_without_creating_a_transcript(self):
        self.chat("--no-session")
        self.send("/restart\r")
        self.wait("Restart requires a saved chat", "first question", "Fixture answered.")
        self.quit()
        self.assertFalse((self.root / ".ben").exists())
        self.assertEqual((self.root / "requests").read_text().splitlines(), ["call"])

    def test_auto_approval_and_paste_cannot_stop_multiple_jobs(self):
        self.chat("--yes", read_only=False)
        for i in (1, 2):
            self.send(f"/bg echo running-{i}; sleep 20\r")
            self.wait(f"running-{i}", f"{i} running")
        self.send("/restart\r")
        self.wait("Stop 2 background tasks and restart? [y/N]")
        self.send("\x1b[200~yes\r\x1b[201~\r")
        self.wait("Restart cancelled", "2 running")
        self.send("/restart\r")
        self.wait("Stop 2 background tasks and restart? [y/N]")
        self.send("\x1b")
        self.wait("Restart cancelled", "2 running", absent=("and restart? [y/N]",))
        self.quit()

    def test_missing_replacement_keeps_chat_and_tasks_open(self):
        self.chat(read_only=False, install=True)
        self.send("/bg echo watching; sleep 20\r")
        self.wait("watching", "1 running")
        self.executable.unlink()
        self.send("/restart\r")
        self.wait("Cannot find the Ben executable", "1 running", absent=("and restart? [y/N]",))
        self.quit()


if __name__ == "__main__":
    unittest.main()
