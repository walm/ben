"""Run python3 tests/external_editor.py after building ./ben. No network."""

import json
import os
from pathlib import Path
import shlex
import sys
import unittest

import terminal


# Record what a real terminal editor sees, then save by replacing the file.
EDITOR = r"""
import json
import os
from pathlib import Path
import stat
import sys
import termios

root = Path(__file__).parent
draft = Path(sys.argv[-1])
flags = termios.tcgetattr(0)[3]
record = {
    "args": sys.argv[1:-1],
    "path": str(draft.resolve()),
    "input": draft.read_text(),
    "mode": stat.S_IMODE(draft.stat().st_mode),
    "tty": all(os.isatty(fd) for fd in (0, 1, 2)),
    "cooked": bool(flags & termios.ICANON) and bool(flags & termios.ECHO),
}
(root / "seen.json").write_text(json.dumps(record))
new = draft.with_suffix(".updated")
new.write_bytes((root / "edit.txt").read_bytes())
new.replace(draft)
if (root / "fail").exists():
    sys.exit(9)
"""


class EditorTest(unittest.TestCase):
    def start_chat(self, *, editor="EDITOR", busy=False):
        fixture = terminal.TerminalTest.fixture(self, parts=("mock answer",))
        self.root = Path(fixture["cwd"])
        program = self.root / "my editor"
        script = self.root / "editor.py"
        script.write_text(EDITOR)
        program.write_text("#!/bin/sh\nexec " + shlex.join([sys.executable, str(script)]) + ' "$@"\n')
        program.chmod(0o700)
        (self.root / "edit.txt").write_bytes("Edited β\r\n  second line\r\n".encode())
        env = fixture["env"]
        self.args = ["--label", "two words"] if editor else []
        if editor:
            env[editor] = shlex.join([str(program), *self.args])
            if editor == "EDITOR":
                env["VISUAL"] = "/usr/bin/false"
        else:
            program.rename(self.root / "vim")
        if busy:
            curl = self.root / "curl"
            curl.write_text(curl.read_text().replace(
                "/bin/sleep 0.03", 'while [ ! -f release ]; do /bin/sleep 0.02; done'))
            self.addCleanup((self.root / "release").touch)
        fixture["args"][0] = os.getenv("BEN_TEST_BINARY", terminal.BEN)
        self.send, self.quit_chat, _ = terminal.TerminalTest.terminal(self, fixture)

    def check_editor(self, draft):
        record = json.loads((self.root / "seen.json").read_text())
        self.assertEqual(record["input"], draft)
        self.assertEqual(record["args"], self.args)
        self.assertTrue(record["tty"])
        self.assertTrue(record["cooked"])
        self.assertEqual(record["mode"] & 0o077, 0)
        self.assertFalse(Path(record["path"]).exists())

    def test_round_trip(self):
        self.start_chat()
        draft = "α first\nsecond"
        self.send(b"\x1b[200~" + draft.encode() + b"\x1b[201~", b"second")
        # Buffered Enter must never submit the result of an external edit.
        returned = self.send(b"\x07\r", b"second line")
        self.assertIn("Edited β".encode(), returned)
        self.check_editor(draft)
        self.assertFalse(list(self.root.rglob("history.json")))
        self.assertFalse(list(self.root.rglob("transcript.json")))
        # Typing a suffix verifies that the editor's final newline was removed
        # and the edited text is still a draft until we press Enter.
        self.send(b"!\r", b"fixture-model", new_prompt=True)
        self.quit_chat()
        transcript, = self.root.rglob("transcript.json")
        self.assertEqual(json.loads(transcript.read_text())[0]["content"], "Edited β\n  second line!")

    def test_empty_draft_with_visual_or_vim_fallback(self):
        for editor in ("VISUAL", None):
            with self.subTest(editor=editor):
                self.start_chat(editor=editor)
                self.send(b"\x07", b"second line")
                self.check_editor("")
                self.send(b"\x03", b"fixture-model", new_prompt=True)
                self.quit_chat()

    def test_failed_edit_preserves_input(self):
        self.start_chat()
        (self.root / "fail").touch()
        self.send(b"keep this", b"fixture-model")
        self.send(b"\x07", b"keep this")
        self.check_editor("keep this")
        self.send(b" too", b"keep this too")
        (self.root / "fail").unlink()
        (self.root / "edit.txt").write_bytes(b"bad\x1b[2Jprompt")
        self.send(b"\x07", b"keep this too")
        self.check_editor("keep this too")
        self.send(b"\x03", b"fixture-model", new_prompt=True)
        self.quit_chat()

    def test_paste_does_not_invoke_editor(self):
        self.start_chat()
        self.send(b"\x1b[200~before\x07after\x1b[201~", b"after")
        self.send(b"\x03", b"fixture-model", new_prompt=True)
        self.quit_chat()
        self.assertFalse((self.root / "seen.json").exists())

    def test_busy_edit_preserves_follow_up(self):
        self.start_chat(busy=True)
        self.send(b"wait\r", b"Esc stop")
        self.send(b"follow-up", b"follow-up")
        self.send(b"\x07", b"second line")
        self.check_editor("follow-up")
        (self.root / "release").touch()
        self.send(b"", b"second line", new_prompt=True)
        self.send(b"\x03", b"fixture-model", new_prompt=True)
        self.quit_chat()
        transcript, = self.root.rglob("transcript.json")
        self.assertEqual(len(json.loads(transcript.read_text())), 2)


if __name__ == "__main__":
    unittest.main()
