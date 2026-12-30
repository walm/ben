"""Drive the fullscreen copy controls on a private PTY, with no system clipboard."""

import base64
import fcntl
import json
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
CLOCK = r"(?:[01]\d|2[0-3]):[0-5]\d"
DURATION = r"Done in (?:<0\.1|\d+(?:\.\d)?)s"
REPLY = rf"{CLOCK} +· +{DURATION} +· +234 tokens"


def mouse(button, x, y, release=False):
    return f"\x1b[<{button};{x};{y}{'m' if release else 'M'}".encode()


class CopyTest(unittest.TestCase):
    def start(self, *args, color=True, mouse=True, lang="en_US.UTF-8", icons=True, history=False,
              prompt=b"examples"):
        flags = args if history else ("--no-session", *args)
        fixture = terminal.TerminalTest.fixture(self, *flags, parts=PARTS, color=color)
        self.provider = Path(fixture["cwd"]) / "curl"
        # Capture OSC 52 strictly inside the PTY. Never send it to the caller's
        # terminal or launch desktop clipboard tools from this suite.
        fixture["env"].update(BEN_CLIPBOARD="osc52", BEN_NO_ANIMATION="1", LANG=lang)
        if "TZ" in os.environ:
            fixture["env"]["TZ"] = os.environ["TZ"]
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
        self.label = "⧉" if icons and lang != "C" else "Copy"
        self.startup = self.send(b"")
        response = self.send(prompt + b"\r")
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
        self.styled = {}
        self.update_rows(response)
        for row in self.rows.values():
            if row.lstrip().startswith(("❯ You", "✦ Ben", "╭─")):
                self.assertNotRegex(row, "⧉|Copy")
        self.assertIn(b"draft", self.send(b"draft"))

    def update_rows(self, response):
        # Ben repaints changed rows at column 1. Find controls by their
        # displayed positions so changes in padding don't break the tests.
        for y, row in re.findall(rb"\x1b\[(\d+);1H(.*?)\x1b\[K", response):
            self.styled[int(y)] = row.decode()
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
        frame = self.send(b"\x15/q\r", quitting=True)
        if b"\x1b[?1003h" in self.startup:
            self.assertIn(b"\x1b[?1003l", frame)
        self.assertEqual(self.proc.wait(timeout=3), 0)

    def assert_copy(self, keys, expected):
        frame = self.send(keys)
        self.assertIn(b"draft", frame)
        payloads = [base64.b64decode(raw, validate=True).decode() for raw in CLIP.findall(frame)]
        self.assertEqual(payloads, [expected])

    def button(self, code=None, prompt=False, index=0):
        pattern = rf"{self.label} +{CLOCK if prompt else REPLY}"
        if code is not None:
            pattern, index = rf"╰─ +{self.label}", code
        footers = sorted(y for y, row in self.rows.items() if re.fullmatch(pattern, row.strip()))
        self.assertTrue(footers, self.rows)
        y = footers[index]
        x = self.rows[y].index(self.label) + len(self.label)  # Last cell of the control.
        return x, y

    def click_copy(self, expected, **target):
        x, y = self.button(**target)
        self.assert_copy(mouse(0, x, y) + mouse(0, x, y, release=True), expected)

    def test_user_markdown_highlights_code_and_copies_source_after_resume(self):
        code = '\t{"count": 1234}'
        prompt = '## Check **this**\n```json\n' + code + '\n```'
        self.start(history=True, prompt=b"\x1b[200~" + prompt.encode() + b"\x1b[201~")
        for resume in (False, True):
            if resume:
                self.update_rows(self.send(b"\x15/resume\r"))
                self.update_rows(self.send(b"\x1b[5~"))  # Reveal the prompt above the reply.
                self.send(b"draft")
            self.assertTrue(any("▌ Check this" in row for row in self.rows.values()), self.rows)
            y = next(y for y, row in self.rows.items() if '"count"' in row)
            self.assertRegex(self.styled[y], r'\x1b\[[0-9;]+m"count"\x1b\[0m')
            self.assertRegex(self.styled[y], r'\x1b\[[0-9;]+m1234\x1b\[0m')
            self.click_copy(code, code=0)
            self.click_copy(prompt, prompt=True)
            self.click_copy(FIRST, code=1)
        self.quit()

    def test_multiline_prompt_and_saved_times_survive_resume(self):
        prompt = "  Review this snippet:\n\tprint('猫')  \n\nKeep **formatting**.  "
        self.start(history=True, prompt=b"\x1b[200~" + prompt.encode() + b"\x1b[201~")
        self.click_copy(prompt, prompt=True)
        # Backdate both messages independently. A fresh clock reading or a
        # duration calculated from the displayed minutes cannot pass here.
        path, = self.provider.parent.rglob("transcript.json")
        user, reply = json.loads(path.read_text())
        self.assertGreater(reply["elapsed_ms"], 0)
        self.assertEqual(reply["turn_tokens"], 234)
        user["timestamp"] -= 7200
        reply["timestamp"] -= 3600
        reply["elapsed_ms"] = 2300
        path.write_text(json.dumps([user, reply]))
        self.update_rows(self.send(b"\x15/resume\r"))
        self.send(b"draft")
        user_time = time.strftime("%H:%M", time.localtime(user["timestamp"]))
        reply_time = time.strftime("%H:%M", time.localtime(reply["timestamp"]))
        self.assertIn(user_time, self.rows[self.button(prompt=True)[1]])
        self.assertRegex(self.rows[self.button()[1]], rf"{reply_time} +· +Done in 2\.3s")
        self.click_copy(prompt, prompt=True)
        self.click_copy(SOURCE)
        self.quit()

    def test_repeated_restarts_keep_the_typed_skill_command_and_reply(self):
        prompt = "/review @src/main.blood"
        self.start(history=True, prompt=prompt.encode())
        self.click_copy(prompt, prompt=True)
        path, = self.provider.parent.rglob("transcript.json")
        before = path.read_bytes()
        user, reply = json.loads(before)
        self.assertNotEqual(user["content"], prompt)
        self.assertEqual(user["original_prompt"], prompt)
        for _ in range(2):
            frame = self.send(b"\x15/restart\r")
            self.assertIn(b"Resumed 2 messages", frame)
            self.rows.clear()
            self.update_rows(frame)
            self.send(b"draft")
            self.click_copy(prompt, prompt=True)
            self.click_copy(reply["content"])
            self.assertEqual(path.read_bytes(), before)
        self.quit()

    def test_streamed_reply_and_earlier_replies_after_resume_copy_raw_markdown(self):
        self.start(history=True)
        self.click_copy(SOURCE)
        # A long second reply puts both the first footer and its own heading
        # outside the viewport. The button must still copy the entire reply.
        second = ("## Summary\n\n" + "".join(f"- Item {i}\n" for i in range(24))
                  + "\nA [link](https://example.test/) and `inline code`.")
        fixture = terminal.TerminalTest.fixture(self, parts=(second,))
        self.provider.write_bytes((Path(fixture["cwd"]) / "curl").read_bytes())
        self.update_rows(self.send(b"\x15another\r"))
        self.update_rows(self.send(b"/resume\r"))
        self.send(b"draft")
        self.click_copy(second, index=-1)
        self.update_rows(self.send(b"\x1b[5~"))  # PgUp to the older footer.
        self.click_copy(SOURCE)
        self.update_rows(self.send(b"\x1b[5~"))
        self.click_copy("examples", prompt=True)
        self.quit()

    def test_unstreamed_source_and_code_use_text_fallback_in_c_locale(self):
        self.start("--no-stream", color=False, lang="C")
        self.assertNotIn(b"\x1b[?1003h", self.startup)
        self.click_copy("examples", prompt=True)
        self.click_copy(SOURCE)
        self.click_copy(FIRST, code=0)
        self.quit()

    def test_explicit_icon_opt_out_in_utf8_terminal(self):
        self.start(icons=False)
        x, y = self.button()
        frame = self.send(mouse(35, x, y))
        self.assertNotIn(b"\x1b]52;", frame)
        self.assertIn(b"\x1b[1;36mCopy\x1b[0m", frame)
        self.click_copy(SOURCE)
        self.click_copy(LAST, code=1)
        self.quit()

    def test_click_copies_only_its_code_then_shortcut_copies_latest(self):
        self.start()
        # Tabs in the first block expand on screen. The second button still
        # needs to point at the correct source after display formatting.
        self.click_copy(LAST, code=1)
        self.click_copy(FIRST, code=0)
        self.assert_copy(b"\x19", LAST)
        self.quit()

    def test_hover_highlights_only_one_copy_control_and_leaves_the_time_dimmed(self):
        self.start()
        self.assertIn(b"\x1b[?1003h", self.startup)
        prompt_x, prompt_y = self.button(prompt=True)
        reply_x, reply_y = self.button()
        code_x, code_y = self.button(code=0)
        normal = "\x1b[2;35m⧉\x1b[0m"
        accent = "\x1b[1;36m⧉\x1b[0m"
        self.assertIn(normal, self.styled[code_y])
        for y in (prompt_y, reply_y):
            self.assertIn(normal, self.styled[y])
            self.assertRegex(self.styled[y], rf"\x1b\[2;35m *{CLOCK}")
        self.assertRegex(self.styled[reply_y], rf"\x1b\[2;35m[^\x1b]*{DURATION}")
        initial = self.styled.copy()

        def hover(x, y):
            frame = self.send(mouse(35, x, y))
            self.assertIn(b"draft", frame)
            self.assertNotIn(b"\x1b]52;", frame)
            self.update_rows(frame)

        hover(prompt_x, prompt_y)
        self.assertEqual(self.styled[prompt_y], initial[prompt_y].replace(normal, accent))
        hover(reply_x, reply_y)
        self.assertEqual(self.styled[prompt_y], initial[prompt_y])
        self.assertEqual(self.styled[reply_y], initial[reply_y].replace(normal, accent))
        self.assertEqual(self.styled[code_y], initial[code_y])
        hover(code_x, code_y)
        self.assertEqual(self.styled[code_y], initial[code_y].replace(normal, accent))
        self.assertEqual(self.styled[reply_y], initial[reply_y])
        hover(60, code_y)
        self.assertEqual(self.styled[code_y], initial[code_y])
        self.click_copy(SOURCE)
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
        self.assertNotIn(b"\x1b[?1003h", self.startup)
        for row in self.rows.values():
            self.assertNotRegex(row, r"⧉|\bCopy\b")
        self.assertTrue(any(re.fullmatch(CLOCK, row.strip()) for row in self.rows.values()))
        self.assertTrue(any(re.fullmatch(REPLY, row.strip()) for row in self.rows.values()))
        self.assert_copy(b"\x19", LAST)
        self.quit()


if __name__ == "__main__":
    unittest.main()
