"""Run with python3 tests/terminal.py after building ./ben. No network required."""

import fcntl
import json
import os
from pathlib import Path
import pty
import re
import shlex
import select
import struct
import subprocess
import tempfile
import termios
import time
import unittest


BEN = Path(os.getenv("BEN_TEST_BINARY", Path(__file__).resolve().parents[1] / "ben")).resolve()
EDITING = b"\x1b[?2004h\r\x1b[J"
RESTORED = b"\x1b[?2004l"

# Delimiter boundaries intentionally fall inside separate SSE events.
PARTS = ("## Rel", "ease\n\nSome *", "*important** text\n\n``",
         "`sh\n**literal**\n`", "``\n\nLast line")
MARKDOWN = "".join(PARTS)


class TerminalTest(unittest.TestCase):
    def fixture(self, *args, parts=PARTS, color=False, read_only=True):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = dict(HOME=home.name, PATH=home.name, TERM="xterm-256color", OPENAI_API_KEY="fixture")
        if not color:
            env["NO_COLOR"] = "1"

        # curl is the only executable on the child's PATH. Drain the config
        # pipe and return a timed reply with fixed counts, without a network.
        usage = dict(prompt_tokens=220, completion_tokens=14)
        if "--no-stream" in args or ("-p" in args and "--json" not in args):
            msg = dict(role="assistant", content="".join(parts))
            reply = json.dumps(dict(choices=[dict(message=msg, finish_reason="stop")], usage=usage))
        else:
            chunks = [dict(choices=[dict(delta=dict(content=p))]) for p in parts]
            chunks[-1]["choices"][0]["finish_reason"] = "stop"
            chunks.append(dict(choices=[], usage=usage))
            reply = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n"
        curl = Path(home.name) / "curl"
        curl.write_text("#!/bin/sh\nwhile IFS= read -r line; do :; done\n/bin/sleep 0.03\n"
                        "printf '%s' " + shlex.quote(reply + "\n200") + "\n")
        curl.chmod(0o700)
        cmd = [BEN, "--no-config", "--provider", "openai", "-m", "fixture-model"]
        if read_only:
            cmd.append("--read-only")
        cmd.extend(args)
        return dict(args=cmd, cwd=home.name, env=env)

    def terminal(self, fixture):
        # These tests check the inline protocol byte by byte. Fullscreen
        # tests inspect the rendered terminal grid in fullscreen.py.
        executable, *args = fixture["args"]
        fixture = dict(fixture, args=[executable, "--inline", *args])
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
        original = termios.tcgetattr(slave)
        proc = subprocess.Popen(**fixture, stdin=slave, stdout=slave, stderr=slave)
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
                    if new_prompt:
                        # Busy turns also enable bracketed paste. Only the
                        # editor paints an input row immediately afterwards.
                        # Ignore transient status rows erased between chunks.
                        output = re.sub(
                            rb"(?:\x1b\[\?2004h)?\r\n  [^\r\n]*(?:Working|Writing|Thinking) [^\r]+\r\n[^\r]*"
                            rb"\r\x1b\[A\x1b\[J\x1b\[A(?:\x1b\[\d+C)?", b"", output)
                        prefix, boundary, turn = output.partition(RESTORED)
                        output = prefix + boundary + turn.replace(RESTORED, b"")
                    return output
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                    self.fail(f"Expected {marker!r} after {keys!r}, received {output!r}")
                output += os.read(master, 16384)

        self.startup = send(b"", b"fixture-model", new_prompt=True)

        def quit_chat():
            send(b"/q\r", RESTORED)
            self.assertEqual(proc.wait(timeout=3), 0)
            self.assertEqual(termios.tcgetattr(slave), original)

        return send, quit_chat, slave

    def test_interactive_chat(self):
        fixture = self.fixture("--no-session", parts=("fixture reply",))
        send, quit_chat, slave = self.terminal(fixture)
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

        # A narrow terminal keeps the approval mode visible ahead of optional metrics.
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 8, 35, 0, 0))
        small = send(b"/t enable c", b"changed")
        self.assertIn(b"/t enable codemode", small)
        self.assertRegex(small.decode(), r"\r\n  read only +· +changed")
        send(b"\x03", b"changed", new_prompt=True)

        quit_chat()

    def test_models_picker_follows_numbered_list_and_resets_metrics(self):
        send, quit_chat, _ = self.terminal(self.fixture("--no-session"))
        send(b"hello\r", b"ctx 234", new_prompt=True)
        listed = send(b"/model --list\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"1  openai:fixture-model", listed)
        second = re.search(rb"2  openai:([^\r\n]+)", listed).group(1)

        send(b"/models\r", b"Select model")
        chosen = send(b"\x1b[B\r", second, new_prompt=True)
        status = chosen.partition(EDITING)[2]
        self.assertIn("ctx —".encode(), status)
        self.assertIn(b"read only", status)
        send(b"/model 1\r", b"fixture-model", new_prompt=True)
        send(b"/model local-test\r", b"local-test", new_prompt=True)
        quit_chat()

    def test_models_picker_uses_visible_chatgpt_catalog_and_only_saves_on_request(self):
        fixture = self.fixture("--no-session")
        root = Path(fixture["cwd"])
        fixture["args"] = [BEN, "--provider", "chatgpt", "--no-session"]
        private = root / ".ben"
        private.mkdir(mode=0o700)
        auth = private / "auth.json"
        auth.write_text(json.dumps({"active": 1, "accounts": [{
            "client_id": "test-client", "subject": "test", "access_token": "fixture",
            "expires_at": int(time.time()) + 3600, "scope": "chatgpt.tokens.use.direct",
            "model": "fixture-model",
        }]}))
        auth.chmod(0o600)
        catalog = {"models": [
            {"visibility": "hide", "slug": "hidden"},
            {"visibility": "list", "slug": "first", "display_name": "First\ninjected"},
            {"visibility": "list", "slug": "fixture-model"},
            {"visibility": "list", "slug": "third", "context_window": 125000},
        ]}
        (root / "curl").write_text(
            "#!/bin/sh\nwhile IFS= read -r line; do :; done\nprintf '%s' "
            + shlex.quote(json.dumps(catalog) + "\n200") + "\n"
        )
        send, quit_chat, _ = self.terminal(fixture)
        panel = send(b"/models\r", b"Esc cancel")
        self.assertIn("› chatgpt:fixture-model ✓".encode(), panel)
        self.assertNotIn(b"hidden", panel)
        self.assertNotIn(b"injected", panel)
        send(b"\x1b[B\r", b"third", new_prompt=True)
        settings = private / "settings.json"
        self.assertFalse(settings.exists())
        self.assertEqual(json.loads(auth.read_text())["accounts"][0]["context_windows"]["third"], 125000)
        send(b"/models --save\r", b"Select model")
        send(b"first\r", b"first", new_prompt=True)
        self.assertEqual(json.loads(settings.read_text())["model"], "first")
        quit_chat()

    def test_plain_models_lists_without_consuming_the_next_command(self):
        fixture = self.fixture("--no-session")
        result = subprocess.run(**fixture, input=b"/models\n/model 2\n/q\n", capture_output=True,
                                timeout=5, check=True)
        self.assertIn(b"1  openai:fixture-model", result.stderr)
        second = re.search(rb"2  openai:([^\r\n]+)", result.stderr).group(1)
        self.assertIn("openai · ".encode() + second, result.stderr)
        self.assertNotIn(b"\x1b", result.stderr)
        self.assertEqual(result.stdout, b"")

    def test_models_picker_filters_providers_and_recovers_from_no_matches(self):
        send, quit_chat, _ = self.terminal(self.fixture("--no-session"))
        send(b"/models\r", b"Select model")
        send(b"ANTHROPICx", b"No matching models")
        # Enter on an empty result must never accept the previous highlight.
        chosen = send(b"\r\x7f\r", b"claude", new_prompt=True)
        self.assertIn("anthropic · ".encode(), chosen)
        self.assertIn(b"claude", chosen.partition(EDITING)[2])
        quit_chat()

    def test_models_picker_escape_keeps_model_and_approval_on_narrow_terminal(self):
        fixture = self.fixture("--mode", "auto", read_only=False)
        send, quit_chat, slave = self.terminal(fixture)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 8, 38, 0, 0))
        send(b"/models\r", b"Select model")
        cancelled = send(b"\x1b[B\x1b", b"fixture-model", new_prompt=True)
        self.assertIn(b"auto edits", cancelled.partition(EDITING)[2])
        current = send(b"/model\r", b"fixture-model", new_prompt=True)
        self.assertIn("openai · fixture-model".encode(), current)
        quit_chat()

    def test_approval_mode_on_status_bar(self):
        labels = rb"ask before changes|auto edits|full|read only"
        red = rb"\x1b\[31mfull\x1b\[0m"
        amber = rb"\x1b\[33mauto edits\x1b\[0m"
        cycle = [b"ask before changes", b"auto edits", b"full"]
        for args, color, mode in [
            ((), True, b"ask before changes"),
            (("--mode", "auto"), True, b"auto edits"),
            (("--mode", "full"), True, b"full"),
            (("--yes",), False, b"full"),
            (("--yes", "--read-only"), True, b"read only"),
        ]:
            with self.subTest(args=args, color=color):
                fixture = self.fixture(*args, color=color, read_only=False)
                send, quit_chat, slave = self.terminal(fixture)
                banner, _, prompt = self.startup.partition(EDITING)
                self.assertNotRegex(banner, labels)
                self.assertEqual(b"Shift+Tab" in prompt, mode != b"read only")
                for step in range(4):
                    expected = mode if mode == b"read only" else cycle[(cycle.index(mode) + step) % 3]
                    frame = send(b"\x1b[Z", b"fixture-model") if step else prompt
                    status = frame.rpartition(b"\r\n")[2]
                    plain = re.sub(rb"\x1b\[[0-9;]+m", b"", status)
                    self.assertRegex(plain.decode(), rf"^  {expected.decode()} +· +fixture-model")
                    self.assertEqual(re.findall(labels, status), [expected])
                    self.assertEqual(bool(re.search(red, status)), color and expected == b"full")
                    self.assertEqual(bool(re.search(amber, status)), color and expected == b"auto edits")
                    if not color:
                        self.assertEqual(status, plain)
                if mode == b"full" and color:
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 8, 35, 0, 0))
                    self.assertRegex(send(b"\x03", mode, new_prompt=True), red)
                quit_chat()

    def test_auto_enables_file_tools_for_the_chat(self):
        send, quit_chat, _ = self.terminal(self.fixture("--no-files", read_only=False))
        self.assertNotIn(b"write", send(b"/tools\r", b"fixture-model", new_prompt=True))
        self.assertIn(b"write", send(b"\x1b[Z/tools\r", b"auto edits", new_prompt=True))
        self.assertIn(b"write", send(b"\x1b[Z/tools\r", b"full", new_prompt=True))
        quit_chat()

    def test_help_commands_and_shortcuts(self):
        for color in [True, False]:
            with self.subTest(color=color):
                send, quit_chat, slave = self.terminal(self.fixture(color=color))
                for keys, cols in [(b"/help\r", 100), (b"/h\r", 38)]:
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, cols, 0, 0))
                    turn = send(keys, b"fixture-model", new_prompt=True)
                    body = turn.partition(RESTORED)[2].partition(EDITING)[0].decode()
                    if color:
                        for command in ["/model", "/review"]:
                            self.assertIn(f"\x1b[1;36m{command}\x1b[0m", body)
                    else:
                        self.assertNotIn("\x1b", body)
                    plain = re.sub(r"\x1b\[[0-9;]+m", "", body)
                    self.assertLess(max(map(len, plain.splitlines())), cols)
                    for text in ["/exit", "/view", "[show|set|file|append|reset]", "Shift+Tab"]:
                        self.assertIn(text, plain)
                quit_chat()

    def test_piped_help_is_plain_and_keeps_stdout_clean(self):
        result = subprocess.run(**self.fixture("--no-session", color=True),
                                input="/help\n/q\n", capture_output=True, text=True,
                                timeout=5, check=True)
        self.assertEqual(result.stdout, "")
        self.assertIn("/review", result.stderr)
        self.assertNotIn("\x1b", result.stderr)

    def test_markdown_chat(self):
        for args, color in [((), True), (("--no-stream",), False)]:
            with self.subTest(args=args, color=color):
                fixture = self.fixture(*args, color=color)
                send, quit_chat, _ = self.terminal(fixture)
                turn = send(b"hello\r", b"fixture-model", new_prompt=True)
                reply = turn.partition(RESTORED)[2].partition(EDITING)[0].decode()
                if color:
                    self.assertRegex(reply, r"\x1b\[[0-9;]+m[^\n]*(Release|important)")
                else:
                    self.assertNotIn("\x1b[", reply)
                plain = re.sub(r"\x1b\[[0-9;]+m", "", reply)
                for text in ("Release", "Some important text", "**literal**", "Last line"):
                    self.assertEqual(plain.count(text), 1, reply)
                self.assertNotIn("## Release", plain)
                self.assertNotIn("```", plain)
                resumed = send(b"/resume\r", b"fixture-model", new_prompt=True)
                preview = resumed.partition(RESTORED)[2].partition(EDITING)[0]
                self.assertIn(b"Release", preview)
                self.assertNotIn(b"## Release", preview)
                self.assertIn(b"**literal**", preview)
                instructions = send(b"/prompt ## Keep **source**\r", b"fixture-model", new_prompt=True)
                self.assertIn(b"## Keep **source**", instructions.partition(RESTORED)[2])
                quit_chat()

                path, = Path(fixture["cwd"]).rglob("transcript.json")
                self.assertEqual(json.loads(path.read_text())[-1]["content"], MARKDOWN)

    def test_history_full_resume_and_clear(self):
        fixture = self.fixture(parts=("sample reply",))
        send, quit_chat, _ = self.terminal(fixture)
        send(b"first prompt\r", b"fixture-model", new_prompt=True)
        send(b"second prompt\r", b"fixture-model", new_prompt=True)
        quit_chat()
        send, quit_chat, _ = self.terminal(fixture)
        recalled = send(b"\x1b[A", b"fixture-model")
        self.assertIn(b"second prompt", recalled)
        send(b"\x03", b"fixture-model", new_prompt=True)
        resumed = send(b"/resume\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"first prompt", resumed)
        self.assertIn(b"second prompt", resumed)
        self.assertEqual(resumed.count(b"sample reply"), 2)
        send(b"/clear\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"4 messages", send(b"/context\r", b"fixture-model", new_prompt=True))
        send(b"/new\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"0 messages", send(b"/context\r", b"fixture-model", new_prompt=True))
        quit_chat()

    def test_live_settings_multiline_and_warning(self):
        fixture = self.fixture("--context-window", "250", "--no-session", parts=("single reply",))
        send, quit_chat, _ = self.terminal(fixture)
        send(b"/e hi", b"/e high")
        send(b"\t\r", b"fixture-model", new_prompt=True)
        listed = send(b"/m --list\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"1  openai:fixture-model", listed)
        send(b"/m 1\r", b"fixture-model", new_prompt=True)
        send(b"first\x1b\rsecond", "│ second".encode())
        answer = send(b"\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"Context 93%", answer)
        self.assertEqual(answer.count(b"single reply"), 1)
        self.assertIn(b"234 (93%)", answer)
        quit_chat()
        self.assertFalse(list(Path(fixture["cwd"]).rglob("history.json")))

    def test_markdown_source_in_pipes(self):
        for args in [(), ("-p", "hello"), ("--json", "-p", "hello")]:
            with self.subTest(args=args):
                fixture = self.fixture("--no-session", *args, color=True)
                result = subprocess.run(**fixture, input="hello\n/q\n", capture_output=True,
                                        text=True, timeout=5, check=True)
                if "--json" in args:
                    events = [json.loads(line) for line in result.stdout.splitlines()]
                    self.assertEqual([e["content"] for e in events if e["type"] == "delta"], list(PARTS))
                    self.assertEqual(events[-1]["content"], MARKDOWN)
                else:
                    self.assertEqual(result.stdout, MARKDOWN + "\n")


if __name__ == "__main__":
    unittest.main()
