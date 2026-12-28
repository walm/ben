"""Exercise the native code worker and the public CLI with an empty PATH."""

import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import unittest


BEN = Path(os.getenv("BEN_TEST_BINARY", Path(__file__).resolve().parents[1] / "ben")).resolve()
TOOLS = [{"name": "read", "description": "Read a file"}]
TIMEOUT = 5


def line(message):
    return (json.dumps(message, ensure_ascii=False) + "\n").encode()


class CodeModeTest(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.options = dict(cwd=self.root, env=dict(HOME=project.name, PATH=""))

    def script(self, code, state="", replies=()):
        records = [dict(code=code, tools=TOOLS, state=state), *replies]
        result = subprocess.run([BEN, "--code-worker"], input=b"".join(map(line, records)),
                                capture_output=True, timeout=TIMEOUT, **self.options)
        self.assertEqual(result.returncode, 0, result.stderr)
        frames = [json.loads(row) for row in result.stdout.splitlines()]
        done = frames.pop()
        self.assertEqual(done["kind"], "done")
        self.assertTrue(all(frame["kind"] == "call" for frame in frames))
        return done, frames

    def test_standalone_binary_checks_tool_permissions(self):
        binary = shutil.copy2(BEN, self.root / "ben")
        (self.root / "hello.txt").write_text("private\nhéllo 🌎\n")
        code = r'''const data = await tools.read({path: "hello.txt"});
                  return [data.split("\n")[1], "write" in tools, "bash" in tools];'''
        result = subprocess.run([binary, "--read-only", "code", "-"], input=code.encode(),
                                capture_output=True, timeout=TIMEOUT, **self.options)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["héllo 🌎", False, False])

        # A non-interactive script cannot approve its own write.
        write = 'await tools.write({path:"blocked.txt", content:"no"})'
        denied = subprocess.run([binary, "code", write], input=b"yes\n", capture_output=True,
                                timeout=TIMEOUT, **self.options)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn(b"Permission denied", denied.stderr)
        self.assertFalse((self.root / "blocked.txt").exists())

    def test_auto_mode_allows_native_writes_and_edits_but_denies_piped_bash(self):
        code = """await tools.write({path:"note", content:"old"})
                  await tools.edit({path:"note", oldText:"old", newText:"edited"})
                  return await tools.bash({command:"echo ran > blocked"})"""
        result = subprocess.run([BEN, "--mode", "auto", "code", code], input=b"yes\n",
                                capture_output=True, timeout=TIMEOUT, **self.options)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Permission denied", result.stderr)
        self.assertEqual((self.root / "note").read_text(), "edited")
        self.assertFalse((self.root / "blocked").exists())

    def test_promise_all_serializes_nested_requests_and_keeps_replies_private(self):
        code = '''const data = await Promise.all(["a", "b"].map(path => tools.read({path})));
                  text(data[0].length); return data[1];'''
        with subprocess.Popen([BEN, "--code-worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, bufsize=0, **self.options) as child:
            try:
                child.stdin.write(line(dict(code=code, tools=TOOLS, state="")))
                for path, content in [("a", "private"), ("b", "two")]:
                    # Check the raw pipe so buffered read-ahead cannot hide a second call.
                    row = b""
                    while b"\n" not in row:
                        self.assertTrue(select.select([child.stdout], [], [], TIMEOUT)[0])
                        chunk = os.read(child.stdout.fileno(), 4096)
                        self.assertTrue(chunk, "Missing call")
                        row += chunk
                    call = json.loads(row)
                    self.assertEqual((call["kind"], call["name"]), ("call", "read"))
                    self.assertEqual(json.loads(call["arguments"]), {"path": path})
                    self.assertFalse(select.select([child.stdout], [], [], 0.025)[0])
                    child.stdin.write(line(dict(ok=True, content=content)))
                stdout, stderr = child.communicate(timeout=TIMEOUT)
                self.assertEqual(child.returncode, 0, stderr)
                done = json.loads(stdout)
                self.assertEqual((done["kind"], done["ok"], done["content"]), ("done", True, "7\ntwo"))
            finally:
                if child.poll() is None:
                    child.kill()

    def test_only_declared_tools_and_no_ambient_apis(self):
        result, calls = self.script('''return [typeof process, typeof fetch, typeof require,
                                     "codemode" in tools, ALL_TOOLS.map(t => t.name)]''')
        self.assertTrue(result["ok"], result)
        self.assertEqual(json.loads(result["content"]), ["undefined"] * 3 + [False, ["read"]])
        self.assertEqual(calls, [])

    def test_only_successful_scripts_commit_store_writes(self):
        saved, _ = self.script('store("n", 4); console.log("saved")')
        self.assertEqual(saved["content"], "saved")
        self.assertEqual(json.loads(saved["state"]), {"n": 4})
        failed, _ = self.script('store("n", 5); await tools.read({path:"x"})',
                                saved["state"], [dict(ok=False, content="Denied")])
        self.assertFalse(failed["ok"])
        self.assertIn("Denied", failed["content"])
        self.assertEqual(failed["state"], saved["state"])
        loaded, _ = self.script('const n = load("n"); store("n", undefined); return n',
                                failed["state"])
        self.assertEqual(loaded["content"], "4")
        self.assertEqual(json.loads(loaded["state"]), {})

    def test_utf8_byte_limits_for_state_arguments_and_output(self):
        large, _ = self.script('store("x", "é".repeat(16384))')
        self.assertFalse(large["ok"])
        self.assertEqual(large["state"], "")
        args, calls = self.script('await tools.read({path: "é".repeat(32768)})')
        self.assertFalse(args["ok"])
        self.assertEqual(calls, [])
        clipped, _ = self.script('return "x" + "🚁".repeat(5000)')
        self.assertTrue(clipped["ok"], clipped)
        self.assertLessEqual(len(clipped["content"].encode()), 16384)
        self.assertTrue(clipped["content"].startswith("x🚁"))
        self.assertNotIn("�", clipped["content"])
        self.assertIn("truncated", clipped["content"])
        smaller, _ = self.script('// @options: {"max_output_tokens": 8}\nreturn "x".repeat(80)')
        self.assertEqual(smaller["content"], "x" * 20 + "\n[truncated]")

    def test_33rd_call_never_reaches_ben(self):
        result, calls = self.script("for (let i = 0; i < 33; i++) await tools.read({i})",
                                    replies=[dict(ok=True, content="")] * 32)
        self.assertFalse(result["ok"])
        self.assertIn("32", result["content"])
        self.assertEqual(len(calls), 32)

    def test_runaway_script_is_interrupted(self):
        # A short deadline should interrupt the VM before the step budget does.
        result, _ = self.script('// @options: {"timeout_ms": 10}\nwhile (true) {}')
        self.assertFalse(result["ok"])
        self.assertRegex(result["content"], r"(?i)(timed out|timeout)")


if __name__ == "__main__":
    unittest.main()
