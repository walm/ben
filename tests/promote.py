"""Verify Ctrl+B hands a running foreground command to Tasks in place."""

import os
from pathlib import Path
import shutil
import unittest

import background
import terminal


@unittest.skipUnless(shutil.which("tmux"), "requires tmux")
class PromoteTest(unittest.TestCase):
    tmux = background.BackgroundTest.tmux
    flags = background.BackgroundTest.flags
    start = background.BackgroundTest.start
    send = background.BackgroundTest.send
    wait = background.BackgroundTest.wait
    quit = background.BackgroundTest.quit
    assert_reaped = background.BackgroundTest.assert_reaped

    def setUp(self):
        fixture = terminal.TerminalTest.fixture(
            self, "--no-session", "--code-mode", read_only=False, parts=("Chat replied.",))
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        root = Path(fixture["cwd"])
        fixture["env"]["EDITOR"] = str(root / "editor")
        hook = root / "before"
        hook.write_text('#!/bin/sh\ncat >> hooks\necho >> hooks\n')
        hook.chmod(0o700)
        fixture["args"].extend(["--pre-bash-hook", str(hook)])
        curl = root / "curl"
        curl.write_text(curl.read_text().replace("#!/bin/sh\n", "#!/bin/sh\necho call >> provider\n"))
        # Neither the PID nor the progress markers appear in the echoed command.
        (root / "report").write_text(
            'echo "$$" >> launches\n'
            'echo "started pid $$"\n'
            'for i in {1..1000}; do [ -f release ] && break; /bin/sleep .02; done\n'
            'echo "finished pid $$" >&2\nexit 7\n')
        (root / "watch").write_text(
            '/bin/sleep 20 &\necho "$$ $!" >> "$1.pids"\necho "$1 online"\nwait\n')
        self.start(fixture)
        self.addCleanup((root / "release").touch)

    def watch(self, name):
        self.send(f"!bash watch {name}\r")
        self.wait(f"{name} online", "Ctrl+B")
        pids = list(map(int, (self.root / f"{name}.pids").read_text().split()))
        self.assertEqual(len(pids), 2)
        return pids

    def test_move_retains_pid_output_and_draft_without_replaying_the_hook(self):
        self.send("!bash report\r")
        self.wait("started pid", "Ctrl+B")
        pid = int((self.root / "launches").read_text())
        self.send("my followup\x02")
        view = self.wait("my followup", "fixture-model", "Ctrl+X", f"started pid {pid}")
        # Check the sidebar itself, not just a copy left in the transcript.
        edge = view.splitlines()[1].rindex("Tasks")
        self.assertTrue(any(f"started pid {pid}" in row[edge:] for row in view.splitlines()))
        os.kill(pid, 0)
        self.send("\r")
        self.wait("❯ You", "my followup", "Chat replied.", "Ctrl+X", "tok/s")
        (self.root / "release").touch()
        self.wait("Exit 7", f"finished pid {pid}", "fixture-model")
        self.assert_reaped([pid])
        self.quit()
        self.assertEqual((self.root / "launches").read_text().splitlines(), [str(pid)])
        self.assertEqual((self.root / "hooks").read_text().splitlines(), ["bash report"])
        self.assertEqual((self.root / "provider").read_text().splitlines(), ["call"])

    def test_queued_prompt_runs_while_promoted_child_is_alive_and_quit_reaps_it(self):
        pids = self.watch("queued")
        self.send("handle this\rnext draft\x02")
        self.wait("❯ You", "handle this", "Chat replied.", "fixture-model", "next draft",
                  "Ctrl+X", "queued online")
        for pid in pids:
            os.kill(pid, 0)
        self.send("\x15")
        self.quit()
        self.assert_reaped(pids)

    def test_stop_selected_promoted_process_group(self):
        pids = self.watch("stop")
        self.send("\x02")
        self.wait("stop online", "Ctrl+X", "fixture-model")
        self.send("\x18")
        self.wait("Stopped", "fixture-model")
        self.assert_reaped(pids)
        self.quit()
        self.assertFalse((self.root / "provider").exists())

    def test_external_editor_keeps_draining_and_can_return_to_a_live_command(self):
        editor = self.root / "editor"
        editor.write_text(
            '#!/bin/sh\n: > release\n'
            'for i in $(seq 1 200); do\n'
            '  if [ -f produced ]; then echo "edited draft" > "$1"; exit 0; fi\n'
            '  sleep .01\ndone\nexit 1\n')
        editor.chmod(0o700)
        (self.root / "writer").write_text(
            'echo waiting\nwhile [ ! -f release ]; do sleep .02; done\n'
            'printf "%0256d\\n" {1..1000}\necho drained\n: > produced\n'
            'while [ ! -f finish ]; do sleep .02; done\necho finished\n')
        self.addCleanup((self.root / "finish").touch)
        self.send("!bash writer\r")
        self.wait("Ctrl+B", "waiting")
        self.send("\x07")
        self.wait("edited draft", "Ctrl+B", "drained")
        self.send("\x02")
        self.wait("edited draft", "Ctrl+X", "drained")
        (self.root / "finish").touch()
        self.wait("edited draft", "Done in", "finished")
        self.send("\x15")
        self.quit()

    def test_foreground_output_limit_is_lifted_only_after_handoff(self):
        (self.root / "noisy").write_text(
            'echo ready\nwhile [ ! -f release ]; do sleep .02; done\n'
            'printf "%0256d\\n" {1..5000}\necho all-done\n')
        self.send("!bash noisy\r")
        self.wait("ready", "Ctrl+B")
        (self.root / "release").touch()
        self.wait("Bash stopped after 1 MiB.", "fixture-model")
        (self.root / "release").unlink()
        self.send("!bash noisy\r")
        self.wait("ready", "Ctrl+B")
        self.send("\x02")
        self.wait("Ctrl+X", "fixture-model")
        (self.root / "release").touch()
        self.wait("Done in", "all-done")
        self.quit()

    def test_pasted_ctrl_b_does_not_detach_and_ctrl_c_still_interrupts(self):
        self.send("\x02")  # Idle input must not affect the next foreground job.
        pids = self.watch("cancel")
        self.send("\x1b[200~\x02draft\x1b[201~")
        self.wait("draft", "Ctrl+B", absent=("Ctrl+X",))
        self.send("\x03")
        self.wait("Interrupted", "fixture-model", absent=("Ctrl+X",))
        self.assert_reaped(pids)
        self.send("\x15")
        self.quit()

    def test_ctrl_b_cannot_grant_or_preselect_a_code_mode_approval(self):
        self.send('/code await tools.bash({command:"bash report"})\r')
        self.wait("Allow? [y/a/N]", "bash report")
        self.send("\x02\r")
        self.wait("Denied", "fixture-model")
        self.assertFalse((self.root / "launches").exists())
        self.assertFalse((self.root / "hooks").exists())
        self.quit()

    def test_promoted_code_mode_bash_stays_local(self):
        self.send('/code await tools.bash({command:"bash report"}); return "Script " + "done"\r')
        self.wait("Allow? [y/a/N]")
        self.send("\x02y\r")
        self.wait("started pid", "Ctrl+B", absent=("Ctrl+X",))
        self.send("\x02")
        self.wait("Ctrl+X", "fixture-model", "Script done")
        (self.root / "release").touch()
        self.wait("Exit 7", "finished pid", "fixture-model")
        self.quit()
        self.assertFalse((self.root / "provider").exists())
        self.assertEqual((self.root / "hooks").read_text().splitlines(), ["bash report"])

    def test_full_task_list_leaves_the_command_running_in_the_foreground(self):
        pids = []
        for i in range(8):
            self.send(f"/bg bash watch job{i}\r")
            self.wait(f"job{i} online", "Ctrl+X")
            pids.extend(map(int, (self.root / f"job{i}.pids").read_text().split()))
        self.send("\x14")
        self.wait("8 running", absent=("Esc close tasks",))
        self.send("!bash report\r")
        self.wait("started pid", "Running…")
        self.send("\x02")
        self.wait("Eight tasks are running.", "started pid", "fixture-model · default", absent=("tok/s",))
        (self.root / "release").touch()
        self.wait("Exit 7", "finished pid", "fixture-model")
        self.quit()
        self.assert_reaped(pids)


if __name__ == "__main__":
    unittest.main()
