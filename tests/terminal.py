"""Run with python3 tests/terminal.py after building ./ben. No network required."""

import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import tempfile
import termios
import time
import unittest


BEN = Path(__file__).resolve().parents[1] / "ben"
EDITING = b"\x1b[?2004h"
RESTORED = b"\x1b[?2004l"

# The only executable on the child's PATH. Consume curl's config pipe and
# return a short, timed SSE response with known input and output token counts.
CURL = """#!/bin/sh
while IFS= read -r line; do :; done
/bin/sleep 0.03
printf '%s' 'data: {"choices":[{"delta":{"content":"fixture reply"},"finish_reason":"stop"}]}

data: {"choices":[],"usage":{"prompt_tokens":220,"completion_tokens":14}}

data: [DONE]

200'
"""


class TerminalTest(unittest.TestCase):
    def test_interactive_chat(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        curl = Path(home.name) / "curl"
        curl.write_text(CURL)
        curl.chmod(0o700)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
        original = termios.tcgetattr(slave)
        proc = subprocess.Popen(
            [BEN, "--no-config", "--no-session", "--read-only", "--provider", "openai",
             "-m", "fixture-model"],
            stdin=slave, stdout=slave, stderr=slave, cwd=home.name,
            env=dict(HOME=home.name, PATH=home.name, TERM="xterm-256color",
                     NO_COLOR="1", OPENAI_API_KEY="fixture"),
        )
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)

        # Each submission owns a fresh editor. Synchronize on the bracketed
        # paste toggle so a banner or an echoed draft cannot satisfy a test.
        def send(keys, marker, *, new_prompt=False):
            if keys:
                os.write(master, keys)
            output = b""
            deadline = time.monotonic() + 4
            while True:
                frame = output.partition(EDITING)[2] if new_prompt else output
                if marker in frame:
                    return output
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                    self.fail(f"Expected {marker!r} after {keys!r}, received {output!r}")
                output += os.read(master, 16384)

        send(b"", b"fixture-model", new_prompt=True)
        menu = send(b"/", b"fixture-model")
        self.assertIn("› /help".encode(), menu)
        self.assertNotIn(b"\x1b[1;36m", menu)
        send(b"\x1b[B", "› /model".encode())
        send(b"\x1b[A", "› /help".encode())
        self.assertNotIn(b"/help", send(b"\x1b", b"fixture-model"))
        send(b"\x03", b"fixture-model", new_prompt=True)

        send(b"/mo", b"/model")
        send(b"\t", b"[id | --list]")
        send(b" another-model\r", b"another-model", new_prompt=True)
        turn = send(b"hello\r", b"tok/s", new_prompt=True)
        self.assertIn(b"fixture reply", turn)
        status = turn.partition(EDITING)[2]
        self.assertIn(b"another-model", status)
        self.assertRegex(status, rb"ctx\s+234\b")
        self.assertRegex(status, rb"\d+(?:\.\d+)?\s+tok/s")
        stats = send(b"/s\r", b"another-model", new_prompt=True).partition(EDITING)[0]
        self.assertIn(b"220", stats)
        self.assertIn(b"14", stats)
        reset = send(b"/m changed\r", b"tok/s", new_prompt=True).partition(EDITING)[2]
        self.assertIn(b"changed", reset)
        self.assertIn("ctx —".encode(), reset)

        # A narrow terminal should drop the optional labels before the counts.
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 8, 35, 0, 0))
        small = send(b"/t enable c", b"tok/s")
        self.assertIn(b"/t enable codemode", small)
        self.assertIn(b"changed", small)
        self.assertNotIn(b"read only", small)
        send(b"\x03", b"changed", new_prompt=True)

        send(b"/q\r", RESTORED)
        self.assertEqual(proc.wait(timeout=3), 0)
        self.assertEqual(termios.tcgetattr(slave), original)


if __name__ == "__main__":
    unittest.main()
