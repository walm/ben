"""Exercise file history across CLI sessions without a live provider."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


BEN = Path(os.getenv("BEN_TEST_BINARY", Path(__file__).resolve().parents[1] / "ben")).resolve()


class EditHistoryTest(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)

    def chat(self, *commands, flags=("--yes",)):
        result = subprocess.run(
            [BEN, "--no-config", "--code-mode", *flags],
            input="\n".join([*commands, "/q", ""]), text=True, capture_output=True,
            cwd=self.root, env=dict(HOME=str(self.root), PATH=""), timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout + result.stderr

    def test_resume_conflict_recovery_and_redo(self):
        a, b = self.root / "a", self.root / "b"
        a.write_text("in progress")
        self.chat('/code await tools.write({path:"a",content:"updated"}); '
                  'await tools.write({path:"b",content:"created"})')
        journal, = self.root.glob(".ben/sessions/*/*/edits.json")
        self.assertEqual(journal.stat().st_mode & 0o077, 0)
        self.assertEqual(len(json.loads(journal.read_text())["done"]), 1)
        self.assertNotIn("in progress", journal.with_name("transcript.json").read_text())
        self.assertIn("Piped undo", self.chat("/undo", flags=("-c",)))
        self.assertIn("read-only", self.chat("/undo", flags=("-c", "--read-only", "--yes")))
        b.write_text("manual edit")
        self.assertIn("Conflict", self.chat("/undo", flags=("-c", "--yes")))
        self.assertEqual((a.read_text(), b.read_text()), ("updated", "manual edit"))
        b.write_text("created")
        self.assertIn("Next redo", self.chat("/undo", "/diff --redo", flags=("-c", "--yes")))
        self.assertFalse(b.exists())
        self.assertEqual(a.read_text(), "in progress")
        self.chat("/redo", flags=("-c", "--yes"))
        self.assertEqual((a.read_text(), b.read_text()), ("updated", "created"))

    def test_failed_script_keeps_undo_and_ephemeral_never_writes_history(self):
        text = self.chat('/code await tools.write({path:"out",content:"first"}); throw Error("stop")',
                         '/diff', '/undo', flags=("--no-session", "--yes"))
        self.assertIn("+first", text)
        self.assertFalse((self.root / "out").exists())
        self.assertFalse((self.root / ".ben").exists())

    def test_new_chat_detaches_history_and_malformed_journal_fails_closed(self):
        text = self.chat('/code await tools.write({path:"out",content:"work"})', '/new', '/undo')
        self.assertIn("Nothing to undo", text)
        journal, = self.root.glob(".ben/sessions/*/*/edits.json")
        journal.write_text("bad data")
        self.assertIn("edits.json", self.chat("/undo", flags=("-c", "--yes")))
        self.assertEqual((self.root / "out").read_text(), "work")
        self.assertEqual(journal.read_text(), "bad data")

    def test_conflicting_spellings_of_one_file_do_not_break_undo(self):
        self.chat('/code await tools.write({path:"a",content:"one"}); '
                  'await tools.write({path:"A",content:"two"})')
        self.chat("/undo", flags=("-c", "--yes"))
        self.assertFalse((self.root / "a").exists())
        self.assertFalse((self.root / "A").exists())

    def test_replaced_workspace_cannot_replay_an_old_journal(self):
        self.chat('/code await tools.write({path:"out",content:"identical"})')
        older = self.root.with_name(self.root.name + "-older")
        self.root.rename(older)
        self.root.mkdir()
        (older / ".ben").rename(self.root / ".ben")
        (older / "out").rename(self.root / "out")
        older.rmdir()
        self.assertIn("Workspace changed", self.chat("/undo", flags=("-c", "--yes")))
        self.assertEqual((self.root / "out").read_text(), "identical")


if __name__ == "__main__":
    unittest.main()
