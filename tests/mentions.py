"""Run python3 tests/mentions.py after building ./ben. Uses only a simulated provider."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

import terminal


MODEL = b"fixture-model"


class MentionTest(unittest.TestCase):
    def start_chat(self, *paths, git=False, busy=False):
        fixture = terminal.TerminalTest.fixture(self, parts=("mock answer",))
        self.root = Path(fixture["cwd"])
        for name in paths:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("Test file contents\n")
        if git:
            subprocess.run([shutil.which("git"), "init", "-q"], cwd=self.root,
                           env=fixture["env"], check=True)
            (self.root / ".gitignore").write_text("private-note.md\n")
            (self.root / "linked-note.md").symlink_to("public-note.md")
        if busy:
            curl = self.root / "curl"
            curl.write_text(curl.read_text().replace(
                "/bin/sleep 0.03", 'while [ ! -f release ]; do /bin/sleep 0.02; done'))
            self.addCleanup((self.root / "release").touch)
        fixture["args"][0] = os.getenv("BEN_TEST_BINARY", terminal.BEN)
        self.send, self.quit_chat, _ = terminal.TerminalTest.terminal(self, fixture)

    def draft(self, keys):
        frame = self.send(keys, MODEL)
        self.assertNotIn(terminal.RESTORED, frame, "completion submitted the prompt")
        return frame

    def test_multiple_references_and_quoted_path(self):
        self.start_chat("src/Parser.blood", "docs/API notes.md")
        menu = self.draft(b"Compare @")
        self.assertIn(b"src/Parser.blood", menu)
        self.assertIn(b"API notes.md", menu)
        matches = self.draft(b"PrSr")
        self.assertIn(b"src/Parser.blood", matches)
        self.assertNotIn(b"API notes.md", matches)
        self.assertIn(b"Compare @src/Parser.blood ", self.draft(b"\t"))
        self.assertIn(b"API notes.md", self.draft(b"with @apnts"))
        expected = b'Compare @src/Parser.blood with @"docs/API notes.md"'
        self.assertIn(expected, self.draft(b"\r"))
        self.assertFalse(list(self.root.rglob("transcript.json")))
        self.send(b"please\r", MODEL, new_prompt=True)
        self.quit_chat()
        transcript, = self.root.rglob("transcript.json")
        self.assertEqual(json.loads(transcript.read_text())[0]["content"], expected.decode() + " please")

    def test_select_different_files_in_skill_prompt(self):
        self.start_chat("src/parser-a.ts", "src/parser-b.ts")
        self.draft(b"/review @parsr")
        self.draft(b"\x1b[B")
        self.assertIn(b"/review @src/parser-b.ts ", self.draft(b"\t"))
        self.draft(b"and @parsr")
        self.draft(b"\x1b[B")
        self.draft(b"\x1b[A")
        self.assertIn(b"/review @src/parser-b.ts and @src/parser-a.ts ", self.draft(b"\r"))
        self.send(b"\x03", MODEL, new_prompt=True)
        self.quit_chat()

    def test_midline_completion_preserves_the_suffix(self):
        self.start_chat("lib/messages.py")
        self.draft("β read  now".encode())
        # The query and its Tab may arrive in the same terminal read.
        completed = self.draft(b"\x1b[D" * 4 + b"@msgs\t")
        self.assertIn("β read @lib/messages.py now".encode(), completed)
        self.send(b"\x03", MODEL, new_prompt=True)
        self.quit_chat()

    def test_email_paste_and_escape_keep_text_literal(self):
        self.start_chat("example.txt")
        self.assertNotIn(b"example.txt", self.draft(b"\x1b[200~@ex\x1b[201~"))
        self.send(b"\x03", MODEL, new_prompt=True)
        self.assertNotIn(b"example.txt", self.draft(b"Send to me@ex"))
        self.assertIn(b"example.txt", self.draft(b" or @ex"))
        dismissed = self.draft(b"\x1b")
        self.assertNotIn(b"example.txt", dismissed)
        self.assertIn(b"Send to me@ex or @ex", dismissed)
        self.send(b"\x03", MODEL, new_prompt=True)
        self.quit_chat()

    def test_no_match_and_new_prompt_refresh(self):
        self.start_chat()
        self.assertIn(b"No matching files", self.draft(b"Look at @nwtst"))
        self.assertIn(b"Look at @nwtst", self.draft(b"\t"))
        (self.root / "new-test.py").touch()
        self.send(b"\x03", MODEL, new_prompt=True)
        self.assertIn(b"new-test.py", self.draft(b"@nwtst"))
        self.send(b"\x03", MODEL, new_prompt=True)
        self.quit_chat()

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_ignored_protected_and_linked_files_are_excluded(self):
        self.start_chat("public-note.md", "private-note.md", ".env.note", ".ben/note.md",
                        "node_modules/note.md", git=True)
        menu = self.draft(b"@note")
        self.assertIn(b"public-note.md", menu)
        for hidden in [b"private-note.md", b".env.note", b".ben/note.md",
                       b"node_modules/note.md", b"linked-note.md"]:
            self.assertNotIn(hidden, menu)
        self.send(b"\x03", MODEL, new_prompt=True)
        self.quit_chat()

    def test_follow_up_can_be_completed_before_turn_finishes(self):
        self.start_chat("src/handler.py", busy=True)
        self.send(b"first task\r", b"Esc stop")
        self.send(b"check @hndlr", b"src/handler.py")
        # Escape closes the picker before it can interrupt the model.
        self.send(b"\x1b", b"check @hndlr")
        self.send(b"\t and @hndlr", b"check @hndlr and @hndlr")
        completed = b"check @hndlr and @src/handler.py"
        self.send(b"\t", completed)
        (self.root / "release").touch()
        self.send(b"", completed, new_prompt=True)
        self.send(b"\x03", MODEL, new_prompt=True)
        self.quit_chat()
        transcript, = self.root.rglob("transcript.json")
        self.assertEqual([msg["content"] for msg in json.loads(transcript.read_text())],
                         ["first task", "mock answer"])


if __name__ == "__main__":
    unittest.main()
