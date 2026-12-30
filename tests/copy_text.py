"""Drive the fullscreen copy controls on a private PTY, with no system clipboard."""

import base64
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import termios
import time
import unittest

import terminal


FIRST = '{\n\t"name": "猫",\n\t"enabled": true\n}'
LAST = 'if ready:\n    print("hello")  \n\n    save()'
PARTS = ("Select **one 猫 cafe\u0301** here.\n\n``", "`json\n" + FIRST[:9],
         FIRST[9:] + "\n```\n\n~~~python\n", LAST + "\n~~~\n\nComplete.  \n")
SOURCE = "".join(PARTS)
CLIP = re.compile(rb"\x1b]52;c;([A-Za-z0-9+/=]+)(?:\x07|\x1b\\)")


def mouse(button, x, y, release=False):
    return f"\x1b[<{button};{x};{y}{'m' if release else 'M'}".encode()


class CopyTest(unittest.TestCase):
    def start(self, *args, color=True, mouse=True, lang="en_US.UTF-8", icons=True, history=False):
        flags = args if history else ("--no-session", *args)
        fixture = terminal.TerminalTest.fixture(self, *flags, parts=PARTS, color=color)
        self.provider = Path(fixture["cwd"]) / "curl"
        # Capture OSC 52 strictly inside the PTY. Never send it to the caller's
        # terminal or launch desktop clipboard tools from this suite.
        fixture["env"].update(BEN_CLIPBOARD="osc52", BEN_NO_ANIMATION="1", LANG=lang)
        if not icons:
            fixture["env"]["BEN_NO_ICONS"] = "1"
        if not mouse:
            fixture["env"]["BEN_NO_MOUSE"] = "1"
        self.master, slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 95, 0, 0))
        self.proc = subprocess.Popen(**fixture, stdin=slave, stdout=slave, stderr=slave)
        self.addCleanup(self.proc.wait)
        self.addCleanup(self.proc.kill)
        self.send(b"")
        response = self.send(b"examples\r")
        self.assertNotIn(b"\x1b]52;", response)
        if color:
            def style(token):
                match = re.search(rb"\x1b\[([0-9;]+)m" + token + rb"\x1b\[0m", response)
                self.assertIsNotNone(match, token)
                return match.group(1)

            self.assertEqual(len({style(b'"name"'), style('"猫"'.encode()), style(b"true")}), 3)
        else:
            self.assertNotRegex(response, rb"\x1b\[[\d;]*m")
        self.rows = {}
        self.update_rows(response)
        self.assertIn(b"draft", self.send(b"draft"))

    def update_rows(self, response):
        # Ben repaints changed rows at column 1. Find controls by their
        # displayed positions so changes in padding don't break the tests.
        for y, row in re.findall(rb"\x1b\[(\d+);1H(.*?)\x1b\[K", response):
            self.rows[int(y)] = re.sub(rb"\x1b\[[\d;]*m", b"", row).decode()

    def send(self, keys, *, quitting=False):
        if keys:
            os.write(self.master, keys)
        frame = b""
        deadline = time.monotonic() + 6
        marker = b"\x1b[?1049l" if quitting else b"\x1b[?25h"
        while marker not in (frame if quitting else frame.partition(b"fixture-model")[2]):
            wait = deadline - time.monotonic()
            if wait <= 0 or not select.select([self.master], [], [], wait)[0]:
                self.fail(f"Missing {marker!r} after {keys!r} in {frame!r}")
            frame += os.read(self.master, 16384)
        return frame

    def quit(self):
        self.send(b"\x15/q\r", quitting=True)
        self.assertEqual(self.proc.wait(timeout=3), 0)

    def assert_copy(self, keys, expected):
        frame = self.send(keys)
        self.assertIn(b"draft", frame)
        payloads = [base64.b64decode(raw, validate=True).decode() for raw in CLIP.findall(frame)]
        self.assertEqual(payloads, [expected])

    def click_copy(self, heading, expected, label="⧉", index=0):
        headers = sorted((y, row) for y, row in self.rows.items() if row.lstrip().startswith(heading))
        self.assertTrue(headers, self.rows)
        y, row = headers[index]
        self.assertNotIn("[Copy]", row)
        self.assertNotIn("⧉" if label == "Copy" else "Copy", row)
        self.assertIn(label, row)
        x = row.index(label) + len(label)  # Last cell of the displayed control.
        self.assert_copy(mouse(0, x, y) + mouse(0, x, y, release=True), expected)

    def test_streamed_reply_and_earlier_replies_after_resume_copy_raw_markdown(self):
        self.start(history=True)
        self.click_copy("✦ Ben", SOURCE)
        second = "## Summary\n\nA [link](https://example.test/) and `inline code`."
        fixture = terminal.TerminalTest.fixture(self, parts=(second,))
        self.provider.write_bytes((Path(fixture["cwd"]) / "curl").read_bytes())
        self.update_rows(self.send(b"\x15another\r"))
        self.update_rows(self.send(b"/resume\r"))
        self.send(b"draft")
        self.click_copy("✦ Ben", second, index=-1)
        self.update_rows(self.send(b"\x1b[5~"))  # PgUp to the older header.
        self.click_copy("✦ Ben", SOURCE)
        self.quit()

    def test_unstreamed_source_and_code_use_text_fallback_in_c_locale(self):
        self.start("--no-stream", color=False, lang="C")
        self.click_copy("✦ Ben", SOURCE, "Copy")
        self.click_copy("╭─ json", FIRST, "Copy")
        self.quit()

    def test_explicit_icon_opt_out_in_utf8_terminal(self):
        self.start(icons=False)
        self.click_copy("✦ Ben", SOURCE, "Copy")
        self.click_copy("╭─ python", LAST, "Copy")
        self.quit()

    def test_click_copies_only_its_code_then_shortcut_copies_latest(self):
        self.start()
        # Tabs in the first block expand on screen. The second button still
        # needs to point at the correct source after display formatting.
        for language, expected in (("python", LAST), ("json", FIRST)):
            self.click_copy(f"╭─ {language}", expected)
        self.assert_copy(b"\x19", LAST)
        self.quit()

    def test_drag_across_styled_wide_text_copies_only_on_release(self):
        self.start()
        y, row = next((y, row) for y, row in self.rows.items() if "Select one" in row)
        start = row.index("one") + 1
        end = start + 10  # Wide 猫 uses two cells and the combining accent uses zero.
        self.assertNotIn(b"\x1b]52;", self.send(mouse(0, start, y) + mouse(32, end, y)))
        self.assert_copy(mouse(0, end, y, release=True), "one 猫 cafe\u0301")
        self.quit()

    def test_paste_and_cleared_transcript_cannot_trigger_copy(self):
        self.start()
        self.assertNotIn(b"\x1b]52;", self.send(b"\x1b[200~\x19\x1b[201~"))
        self.send(b"\x15/clear\r")
        self.assertNotIn(b"\x1b]52;", self.send(b"\x19"))
        self.quit()

    def test_keyboard_copy_with_mouse_and_color_disabled(self):
        self.start("--no-stream", color=False, mouse=False)
        for row in self.rows.values():
            if row.lstrip().startswith(("✦ Ben", "╭─")):
                self.assertNotRegex(row, "⧉|Copy")
        self.assert_copy(b"\x19", LAST)
        self.quit()


if __name__ == "__main__":
    unittest.main()
