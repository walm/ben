"""Exercise the active terminal against a gated curl fixture. No network."""

import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
import time
import unittest

import terminal


# The fixture waits for specific signals instead of relying on the terminal
# and simulated model running at a particular relative speed.
PROVIDER = r'''
import json
from pathlib import Path
import sys
import time

line = next(s for s in sys.stdin if s.startswith("data-binary = "))
request = json.loads(json.loads(line.split(" = ", 1)[1]))
messages = request["messages"]
last = messages[-1]
with open("requests.jsonl", "a") as log:
    print(json.dumps(last), file=log)

def answer(text):
    return {"role": "assistant", "content": text}

def call(name, **args):
    function = {"name": name, "arguments": json.dumps(args)}
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": "test-call", "type": "function", "function": function}
    ]}

prompt = last["content"]
if last["role"] == "tool":
    if messages[-3]["content"] == "edit and run":
        msg = call("bash", command="echo shell > greeting.txt")
    elif messages[-3]["content"] == "stages":
        msg = call("bash", command="echo stage-failed >&2; exit 7")
    elif last.get("tool_call_id") == "quick":
        msg = answer("Joined " + " then ".join(m["content"] for m in messages[-2:]))
    else:
        msg = answer("Result received.")
else:
    if prompt in {"first", "propose", "stall"} or prompt.endswith(("\n\nreview fixture", "\nslow job")):
        Path("waiting").touch()
        until = time.monotonic() + 10
        while not Path("release").exists() and time.monotonic() < until:
            time.sleep(.01)
    if prompt in {"propose", "allow", "edit and run"}:
        msg = call("write", path="result.txt", content="changed")
    elif prompt.startswith('Read @"'):
        Path("initial-request.json").write_text(json.dumps(request))
        msg = call("read", path=json.loads(prompt[len("Read @"):]))
    elif prompt == "long task":
        msg = call("bash", command="echo $$ > running; /bin/sleep 10")
    elif prompt == "workers":
        msg = call("subagent", task="slow job")
        quick = call("subagent", task="quick job")["tool_calls"][0]
        quick["id"] = "quick"
        msg["tool_calls"].append(quick)
    elif prompt.endswith("\nslow job"):
        msg = answer("slow finding")
    elif prompt.endswith("\nquick job"):
        msg = answer("quick finding")
    elif prompt == "stages":
        # All twelve numbered rows arrive beyond the model's 32 KiB cap.
        msg = call("bash", command=r"""printf '%064d\n' {1..512}
printf 'row-%02d\n' {1..12}
while [ ! -f release ]; do /bin/sleep 0.02; done""")
    elif prompt == "watch":
        msg = call("bash", command=r"""for i in {1..55}; do echo "output-$i"; done
printf '\033[95mend-of-preview\n'
while [ ! -f release ]; do /bin/sleep 0.02; done""")
    elif prompt == "preview":
        msg = call("bash", command="echo first\n# \x1b[95mcheck this\necho last > greeting.txt")
    else:
        msg = answer("Received " + prompt + ".")

finish = "tool_calls" if "tool_calls" in msg else "stop"
print(json.dumps({"choices": [{"message": msg, "finish_reason": finish}],
                  "usage": {"prompt_tokens": 15, "completion_tokens": 5}}))
sys.stdout.write("200")
'''


def plain(frame):
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", frame.decode())


class ColoredPanelTest(unittest.TestCase):
    def test_completed_output_is_dim_until_expanded(self):
        fixture = terminal.TerminalTest.fixture(self, color=True, read_only=False)
        fixture["args"][0] = os.getenv("BEN_TEST_BINARY", terminal.BEN)
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        send, quit_chat, _ = terminal.TerminalTest.terminal(self, fixture)
        panel = send(b"!printf 'step-%d\\n' {1..4}\r", b"fixture-model", new_prompt=True)
        self.assertIn("[1 line collapsed]", plain(panel))
        for i in range(2, 5):
            self.assertRegex(panel.decode(), rf"\x1b\[2m(?:│ )?step-{i}\x1b\[0m")
        expanded = send(b"/expand\r", b"fixture-model", new_prompt=True)
        self.assertIn("│ step-1\r\n│ step-2\r\n│ step-3\r\n│ step-4", plain(expanded))
        self.assertNotRegex(expanded.decode(), r"\x1b\[2m(?:│ )?step-")
        quit_chat()


class LiveTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        env = dict(HOME=home.name, PATH=home.name + ":/bin:/usr/bin",
                   TERM="xterm-256color", OPENAI_API_KEY="fixture", NO_COLOR="1")
        (self.root / "provider.py").write_text(PROVIDER)
        curl = self.root / "curl"
        curl.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + " provider.py\n")
        curl.chmod(0o700)
        args = [os.getenv("BEN_TEST_BINARY", terminal.BEN), "--no-config", "--files",
                "--provider", "openai", "-m", "fixture-model"]
        self.send, self.quit_chat, _ = terminal.TerminalTest.terminal(
            self, dict(args=args, cwd=home.name, env=env))

    def wait_for(self, name):
        until = time.monotonic() + 3
        while not (self.root / name).exists():
            if time.monotonic() > until:
                self.fail(f"Timed out waiting for fixture signal {name!r}")
            time.sleep(.01)

    def requests(self):
        return [json.loads(row) for row in (self.root / "requests.jsonl").read_text().splitlines()]

    def test_edit_history_stays_local_across_a_supervised_turn(self):
        target = self.root / "result.txt"
        target.write_text("unsaved local draft")
        self.send(b"allow\r", b"Allow once?")
        self.send(b"y\r", b"fixture-model", new_prompt=True)
        self.assertEqual(target.read_text(), "changed")
        diff = self.send(b"/diff\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"-unsaved local draft", diff)
        self.assertIn(b"+changed", diff)
        self.send(b"/undo\r", b"fixture-model", new_prompt=True)
        self.assertEqual(target.read_text(), "unsaved local draft")
        self.send(b"/redo\r", b"fixture-model", new_prompt=True)
        self.assertEqual(target.read_text(), "changed")
        self.assertEqual(len(self.requests()), 2)
        self.assertNotIn("unsaved local draft", (self.root / "requests.jsonl").read_text())
        self.quit_chat()

    def test_shift_tab_switches_back_to_ask_before_a_live_write(self):
        self.send(b"pro\x1b[Z", b"auto edits")
        active = self.send(b"pose\r", b"Esc stop")
        self.assertRegex(active.decode(), r"\r\n  auto edits +· +fixture-model · default · Working")
        self.wait_for("waiting")
        self.send(b"\x1b[Z", b"full")
        switched = self.send(b"\x1b[Z", b"ask before changes")
        self.assertRegex(switched.decode(), r"\r\n  ask before changes +· +fixture-model · default · Working")
        (self.root / "release").touch()
        self.send(b"", b"Allow once?")
        self.send(b"\r", b"ask before changes", new_prompt=True)
        self.assertFalse((self.root / "result.txt").exists())
        self.assertIn("Permission denied", self.requests()[1]["content"])
        self.quit_chat()

    def test_shift_tab_enables_auto_approval_without_losing_follow_up(self):
        self.send(b"propose\r", b"Esc stop")
        self.wait_for("waiting")
        self.send(b"follow up\x1b[Z", b"auto edits")
        (self.root / "release").touch()
        frame = self.send(b"", b"auto edits", new_prompt=True)
        self.assertNotIn(b"Allow once?", frame)
        self.assertEqual((self.root / "result.txt").read_text(), "changed")
        self.send(b"\x1b[Z", b"full")
        self.send(b"\x1b[Z", b"ask before changes")
        self.send(b"\r", b"fixture-model", new_prompt=True)
        self.assertEqual(self.requests()[-1]["content"], "follow up")
        self.quit_chat()

    def test_shift_tab_does_not_answer_a_pending_approval(self):
        self.send(b"allow\r", b"Allow once?")
        pending = self.send(b"\x1b[Z", b"auto edits")
        self.assertIn(b"Allow once?", pending)
        self.send(b"\r", b"auto edits", new_prompt=True)
        self.assertFalse((self.root / "result.txt").exists())
        self.assertIn("Permission denied", self.requests()[1]["content"])
        self.send(b"allow\r", b"fixture-model", new_prompt=True)
        self.assertEqual((self.root / "result.txt").read_text(), "changed")
        self.quit_chat()

    def test_auto_edits_still_ask_for_bash_and_full_only_applies_after_answering(self):
        self.send(b"\x1b[Z", b"auto edits")
        frame = self.send(b"edit and run\r", b"Allow once?")
        self.assertIn(b"Bash command", frame)
        self.assertEqual((self.root / "result.txt").read_text(), "changed")
        pending = self.send(b"\x1b[Z", b"full")
        self.assertIn(b"Allow once?", pending)
        refused = self.send(b"\r", b"full", new_prompt=True)
        self.assertIn(b"Permission denied", refused)
        self.assertNotIn("· bash$", plain(refused))
        self.assertFalse((self.root / "greeting.txt").exists())
        self.assertIn("Permission denied", self.requests()[2]["content"])
        approved = plain(self.send(b"preview\r", b"full", new_prompt=True))
        self.assertIn("· bash$ echo first", approved)
        self.assertIn("│ first", approved)
        self.assertNotIn("› bash", approved)
        self.assertNotIn("ok ·", approved)
        self.assertEqual((self.root / "greeting.txt").read_text(), "last\n")
        self.quit_chat()

    def test_read_only_skill_locks_then_restores_approval_mode(self):
        self.send(b"\x1b[Z", b"auto edits")
        self.send(b"/review review fixture\r", b"read only")
        self.wait_for("waiting")
        frame = self.send(b"draft\x1b[Z", b"draft")
        self.assertIn(b"read only", frame)
        self.assertNotIn(b"auto edits", frame)
        (self.root / "release").touch()
        self.send(b"", b"auto edits", new_prompt=True)
        self.send(b"\x03", b"auto edits", new_prompt=True)
        self.quit_chat()

    def test_default_command_panels_shrink_after_completion_and_keep_each_result(self):
        self.send(b"\x1b[Z", b"auto edits")
        self.send(b"\x1b[Z", b"full")
        self.addCleanup((self.root / "release").touch)
        running = self.send(b"stages\r", b"row-12")
        self.assertNotIn(b"Done", running)
        (self.root / "release").touch()
        turn = plain(running + self.send(b"", b"fixture-model", new_prompt=True))
        self.assertIn("└─ Done in ", turn)
        before, after = turn.split("└─ Done in ", 1)
        # A live panel follows ten rows. Once complete it keeps just three.
        panels = before.split("· bash$ printf")[1:]
        self.assertGreaterEqual(len(panels), 2)
        self.assertIn("└─ Running…", panels[-2])
        for panel, count in zip(panels[-2:], (10, 3)):
            self.assertIn(f"[{524 - count} lines collapsed]", panel)
            rows = [line.strip() for line in panel.splitlines() if line.strip().startswith("│ ")]
            self.assertEqual(rows, [f"│ row-{i:02}" for i in range(13 - count, 13)])
        self.assertIn("/expand 1", panels[-1])
        self.assertNotIn("› bash", turn)
        second = after.rpartition("· bash$ echo")[2]
        self.assertIn("│ stage-failed", second)
        self.assertIn("└─ Failed · Exit 7", second)
        self.assertNotIn("row-12", second)
        self.assertIn("Result received.", second)
        # The short failure must not replace the earlier collapsed output.
        expanded = self.send(b"/expand\r", b"fixture-model", new_prompt=True)
        self.assertEqual(expanded.count(b"row-01"), 1)
        self.assertEqual(expanded.count(b"stage-failed"), 0)
        _, success, failure = self.requests()
        self.assertIn("[truncated]", success["content"])
        self.assertNotIn("row-12", success["content"])
        self.assertIn("Exit 7", failure["content"])
        self.quit_chat()

    def test_verbose_toggles_inspection_details_without_disabling_commands(self):
        (self.root / "note.txt").write_text("private fixture text\n")
        for value in ("on", "off"):
            self.send(f"/verbose {value}\r".encode(), b"fixture-model", new_prompt=True)
            read = plain(self.send(b'Read @"note.txt"\r', b"fixture-model", new_prompt=True))
            self.assertEqual("private fixture text" in read, value == "on")
            panel = self.send(b"!printf 'line-%d\\n' {1..4}\r", b"fixture-model", new_prompt=True)
            self.assertIn(b"[1 line collapsed]", panel)
            self.assertIn("│ line-2\r\n│ line-3\r\n│ line-4", plain(panel))
            self.assertNotIn(b"\x1b[2m", panel)
        self.quit_chat()

    def test_verbose_parallel_panels_show_early_results_in_request_order(self):
        self.send(b"/verbose on\r", b"fixture-model", new_prompt=True)
        self.send(b"/tools enable subagent\r", b"fixture-model", new_prompt=True)
        self.addCleanup((self.root / "release").touch)
        # Match both panels in one redraw while the first worker is still gated.
        running = plain(self.send(b"workers\r", b"Done in "))
        self.wait_for("waiting")
        quick = r"· subagent\$ quick job\r\n│ quick finding\r\n└─ Done in "
        self.assertRegex(running, r"· subagent\$ slow job\r\n└─ Running…[^\r]*\r\n" + quick)
        self.assertNotIn("slow finding", running)
        (self.root / "release").touch()
        final = plain(self.send(b"", b"fixture-model", new_prompt=True))
        self.assertRegex(final, r"· subagent\$ slow job\r\n│ slow finding\r\n└─ Done in [^\r]*\r\n" + quick)
        self.assertIn("Joined slow finding then quick finding", final)
        self.quit_chat()

    def test_local_bash_panels_work_without_a_provider_or_extra_approval(self):
        cmd = b"!for i in {1..11}; do echo item-$i; done; printf 'last'; exit 3\r"
        result = plain(self.send(cmd, b"fixture-model", new_prompt=True))
        self.assertIn("· bash$ for i", result)
        self.assertIn("[9 lines collapsed]", result)
        self.assertIn("│ item-10\r\n│ item-11\r\n│ last", result)
        self.assertIn("└─ Failed · Exit 3", result)
        self.assertNotIn("Allow once?", result)
        self.assertNotIn("item-1\r", result)
        self.assertEqual(result.count("Exit 3"), 1)
        self.assertFalse((self.root / "requests.jsonl").exists())
        self.quit_chat()

    def test_local_code_panels_preserve_approvals_store_and_edits(self):
        self.send(b"/tools enable codemode\r", b"fixture-model", new_prompt=True)
        script = (b'/code await tools.bash({command:"echo first"}); '
                  b'await tools.bash({command:"echo second"}); '
                  b'await tools.write({path:"a",content:"changed"}); '
                  b'store("name","saved"); return "finished"\r')
        self.send(script, b"Allow once?")
        for expected in ["first", "second"]:
            panel = plain(self.send(b"y\r", b"Allow once?"))
            self.assertIn(f"· bash$ echo {expected}", panel)
            self.assertIn(f"│ {expected}", panel)
            self.assertEqual(panel.count("└─ Done in "), 1)
        self.assertIn(b"finished", self.send(b"y\r", b"fixture-model", new_prompt=True))
        self.assertEqual((self.root / "a").read_text(), "changed")
        self.send(b"/undo\r", b"fixture-model", new_prompt=True)
        self.assertFalse((self.root / "a").exists())
        result = self.send(b'/code return load("name")\r', b"fixture-model", new_prompt=True)
        self.assertIn(b"saved", result)
        self.assertFalse((self.root / "requests.jsonl").exists())
        self.quit_chat()

    def test_allow_prompt_spans_code_tools_and_resets_before_next_script(self):
        self.send(b"/tools enable codemode\r", b"fixture-model", new_prompt=True)
        script = (b'/code await tools.bash({command:"echo first"}); '
                  b'await tools.write({path:"a",content:"changed"}); return "finished"\r')
        self.send(script, b"Allow once?")
        result = plain(self.send(b"a\r", b"fixture-model", new_prompt=True))
        self.assertIn("Allowed all for this prompt", result)
        self.assertIn("finished", result)
        self.assertEqual((self.root / "a").read_text(), "changed")
        self.send(b'/code await tools.write({path:"a",content:"next"})\r', b"Allow once?")
        self.send(b"\r", b"fixture-model", new_prompt=True)
        self.assertEqual((self.root / "a").read_text(), "changed")
        self.quit_chat()

    def test_expand_replays_numbered_panels_across_turns_without_rerunning(self):
        self.send(b"/verbose on\r", b"fixture-model", new_prompt=True)
        for number, name in enumerate(("alpha", "beta"), start=1):
            cmd = f"!printf '{name}-%02d\\n' {{1..13}}; echo {name} >> runs\r"
            panel = self.send(cmd.encode(), b"fixture-model", new_prompt=True)
            self.assertIn(b"[10 lines collapsed]", panel)
            self.assertIn(f"/expand {number}".encode(), panel)
        listing = self.send(b"/expand list\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"alpha-", listing)
        self.assertIn(b"beta-", listing)
        choices = self.send(b"/expand ", b"alpha-")
        self.assertIn(b"/expand 2", choices)
        self.assertIn(b"13 lines", choices)
        self.send(b"\x03", b"fixture-model", new_prompt=True)
        for request, name in [(b"/expand\r", "beta"), (b"/expand 1\r", "alpha")]:
            expanded = plain(self.send(request, b"fixture-model", new_prompt=True))
            self.assertEqual(re.findall(r"(?:alpha|beta)-\d+", expanded),
                             [f"{name}-{i:02}" for i in range(1, 14)])
        self.send(b"/clear\r", b"fixture-model", new_prompt=True)
        empty = self.send(b"/expand 1\r", b"fixture-model", new_prompt=True)
        self.assertNotIn(b"alpha-", empty)
        self.assertIn(b"No ", empty)
        self.assertEqual((self.root / "runs").read_text(), "alpha\nbeta\n")
        self.assertFalse((self.root / "requests.jsonl").exists())
        self.quit_chat()

    def test_expand_retains_early_lines_beyond_scrollback_and_sanitizes_controls(self):
        self.send(b"/verbose on\r", b"fixture-model", new_prompt=True)
        # 2,200 rows of 65 bytes exceed both the model and PgUp buffers.
        cmd = b"!printf '\\033[95mfirst-%s\\n' hidden; printf '%064d\\n' {1..2200}\r"
        self.send(cmd, b"fixture-model", new_prompt=True)
        expanded = self.send(b"/expand\r", b"fixture-model", new_prompt=True)
        self.assertEqual(expanded.count(b"first-hidden"), 1)
        self.assertEqual(expanded.count(b"\x1b[95m"), 0)
        self.assertEqual(len(re.findall(rb"\d{64}", expanded)), 2200)
        self.assertFalse((self.root / "requests.jsonl").exists())
        self.quit_chat()

    def offer_expansion(self, *, mouse=False):
        cmd = b"!printf 'report-%02d\\n' {1..13}; echo ran >> runs\r"
        prompt = self.send(cmd, b"\x1b[6n" if mouse else b"fixture-model", new_prompt=True)
        self.assertIn(b"Ctrl+O", prompt)
        self.assertNotIn(b"\x1b[?1000h", prompt)
        if mouse:
            # A PTY has no emulator. Reply to Ben's cursor query with the
            # draft on row 21, deliberately away from the bottom of the screen.
            enabled = self.send(b"\x1b[21;3R", b"\x1b[?1000h")
            if b"\x1b[?1006h" not in enabled:
                self.send(b"", b"\x1b[?1006h")

    def test_expand_shortcut_works_without_a_cursor_reply_and_preserves_a_draft(self):
        self.offer_expansion()
        self.send(b"\x1b[200~my draft\nsecond line\x1b[201~", b"second line")
        # Move to the start so the next insertion also checks caret restoration.
        expanded = self.send(b"\x01\x0f", b"report-01")
        if b"second line" not in expanded.partition(b"report-01")[2]:
            expanded += self.send(b"", b"second line")
        self.assertIn(b"report-13", expanded)
        self.assertNotIn(b"Ctrl+O", expanded.partition(b"report-13")[2])
        self.assertFalse((self.root / "requests.jsonl").exists())
        next_turn = self.send(b"\x0fcomplete \r", b"fixture-model", new_prompt=True)
        self.assertNotIn(b"report-01", next_turn)
        self.assertNotIn(b"Ctrl+O", next_turn)
        self.assertEqual([r["content"] for r in self.requests()], ["complete my draft\nsecond line"])
        self.assertEqual((self.root / "runs").read_text(), "ran\n")
        self.quit_chat()

    def test_expand_mouse_targets_prompt_hint_and_transcript_once_each(self):
        # The hint is just below the prompt. The count, three output rows,
        # footer and blank separator put the count six rows above the prompt.
        for row in (22, 15):
            self.offer_expansion(mouse=True)
            click = f"\x1b[<0;6;{row}M\x1b[<0;6;{row}m".encode()
            expanded = self.send(click, b"report-01")
            if b"fixture-model" not in expanded.partition(b"report-01")[2]:
                expanded += self.send(b"", b"fixture-model")
            self.assertEqual(re.findall(rb"report-(\d+)", expanded),
                             [f"{i:02}".encode() for i in range(1, 14)])
            self.assertIn(b"\x1b[?1000l", expanded)
            self.assertIn(b"\x1b[?1006l", expanded)
        self.assertEqual((self.root / "runs").read_text(), "ran\nran\n")
        self.assertFalse((self.root / "requests.jsonl").exists())
        self.quit_chat()

    def test_expand_mouse_ignores_other_events_and_esc_releases_capture(self):
        self.send(b"/verbose on\r", b"fixture-model", new_prompt=True)
        self.offer_expansion(mouse=True)
        # Release, wheel, drag, right button, unrelated text, empty space.
        ignored = (b"\x1b[<0;6;22m\x1b[<64;6;22M\x1b[<32;6;22M"
                   b"\x1b[<2;6;22M\x1b[<0;6;10M\x1b[<0;97;22M")
        frame = self.send(ignored + b"\x1b", b"\x1b[?1000l")
        frame += self.send(b"\x1b[<0;6;22M\x0fdraft\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"\x1b[?1006l", frame)
        self.assertNotIn(b"report-01", frame)
        self.assertEqual([r["content"] for r in self.requests()], ["draft"])
        self.assertIn(b"report-01", self.send(b"/expand\r", b"fixture-model", new_prompt=True))
        self.quit_chat()

    def test_expand_mouse_releases_capture_before_pager_editor_or_submission(self):
        self.send(b"/verbose on\r", b"fixture-model", new_prompt=True)
        editor = self.root / "vim"
        editor.write_text("#!/bin/sh\necho entered-editor\n")
        editor.chmod(0o700)
        for key, boundary in [(b"\x1b[5~", b"\x1b[?1049h"), (b"\x07", b"entered-editor"),
                              (b"\r", terminal.RESTORED)]:
            self.offer_expansion(mouse=True)
            before, _, after = self.send(key, boundary).partition(boundary)
            self.assertIn(b"\x1b[?1000l", before)
            self.assertIn(b"\x1b[?1006l", before)
            if key == b"\x1b[5~":
                after = self.send(b"\x1b", b"\x1b[?1049l")
            if b"fixture-model" not in after:
                self.send(b"", b"fixture-model")
        self.quit_chat()

    def test_idle_page_up_reopens_collapsed_output_without_changing_the_draft(self):
        done = self.send(b"!for i in {1..60}; do echo task-$i; done\r", b"fixture-model", new_prompt=True)
        self.assertIn(b"[57 lines collapsed]", done)
        self.send(b"my draft", b"my draft")
        latest = self.send(b"\x1b[5~", b"Esc prompt")
        self.assertIn(b"task-60", latest)
        self.assertNotIn(b"task-1\r", latest)
        first = self.send(b"\x1b[H", b"Esc prompt")
        self.assertIn(b"task-1\r", first)
        # A paste in the pager must not close it, edit or submit the draft.
        self.send(b"\x1b[200~qignore\r\x1b[201~\x1b", b"\x1b[?1049l")
        self.send(b" intact\r", b"fixture-model", new_prompt=True)
        self.assertEqual([r["content"] for r in self.requests()], ["my draft intact"])
        self.quit_chat()

    def test_progress_animation_and_scrollable_command_output(self):
        pending = self.send(b"watch\r", b"Allow once?")
        self.assertNotIn("└─ Running", plain(pending))
        frame = self.send(b"y\r", b"end-of-preview\r")
        self.assertIn(b"PgUp output", frame)
        self.assertNotIn(b"\x1b[95m", frame)
        page = self.send(b"\x1b[5~", b"PgUp/PgDn")
        self.assertIn(b"output-55", page)
        self.assertNotIn(b"\x1b[95m", page)
        self.assertNotIn(b"output-1\r", page)
        older = self.send(b"\x1b[5~", b"PgUp/PgDn")
        self.assertIn(b"output-30", older)
        self.assertNotIn(b"output-55", older)
        top = self.send(b"\x1b[H", b"PgUp/PgDn")
        self.assertIn(b"output-1\r", top)
        last = self.send(b"\x1b[F", b"PgUp/PgDn")
        self.assertIn(b"output-55", last)
        self.send(b"\x1b", b"\x1b[?1049l")
        (self.root / "release").touch()
        self.send(b"", b"fixture-model", new_prompt=True)
        self.assertEqual(len(self.requests()), 2)
        self.quit_chat()

    def test_queue_and_preserve_unsubmitted_draft(self):
        self.send(b"first\r", b"Esc stop")
        self.wait_for("waiting")
        self.send(b"\x1b[5~", b"PgUp/PgDn")
        self.send(b"\x1b", b"\x1b[?1049l")  # Escape exits scrollback first.
        self.send(b"second\rthird\rdraft", b"draft")
        (self.root / "release").touch()
        reply = self.send(b"", b"fixture-model")
        self.assertIn(b"Received third.", reply)
        self.send(b" completed\r", b"fixture-model")
        self.assertEqual([r["content"] for r in self.requests()],
                         ["first", "second", "third", "draft completed"])
        self.quit_chat()

    def test_escape_during_model_clears_queue_and_keeps_chat_alive(self):
        self.send(b"stall\r", b"Esc stop")
        self.wait_for("waiting")
        self.send(b"drop me\r", b"1 queued")
        cancelled = self.send(b"\x1b", b"fixture-model")
        self.assertIn(b"Interrupted", cancelled)
        self.send(b"continue\r", b"fixture-model")
        self.assertEqual([r["content"] for r in self.requests()], ["stall", "continue"])
        self.quit_chat()

    def test_file_reference_reaches_the_provider_before_content_is_read(self):
        (self.root / "example notes.md").write_text("only visible after read\n")
        self.send(b"Read @xmplnt\t", b'@"example notes.md"')
        self.send(b"\r", b"fixture-model", new_prompt=True)
        first = (self.root / "initial-request.json").read_text()
        self.assertNotIn("only visible after read", first)
        self.assertIn("@path", json.loads(first)["messages"][0]["content"])
        prompt, result = self.requests()
        self.assertEqual(prompt["content"], 'Read @"example notes.md"')
        self.assertEqual(result["role"], "tool")
        self.assertIn("only visible after read", result["content"])
        self.quit_chat()

    def test_open_picker_survives_approval_and_return_to_idle(self):
        (self.root / "checklist.md").touch()
        self.send(b"propose\r", b"Esc stop")
        self.wait_for("waiting")
        self.send(b"Check @cklst", b"checklist.md")
        (self.root / "release").touch()
        self.send(b"", b"Allow once?")
        # Enter belongs to the approval prompt while the file menu is hidden.
        self.send(b"\r", b"checklist.md", new_prompt=True)
        self.assertFalse((self.root / "result.txt").exists())
        self.assertIn("Permission denied", self.requests()[1]["content"])
        self.send(b"\t", b"Check @checklist.md ")
        self.send(b"\x03", b"fixture-model", new_prompt=True)
        self.quit_chat()

    def test_escape_during_bash_restores_the_editor(self):
        self.send(b"long task\r", b"Allow once?")
        self.send(b"y\r", "Running…".encode())
        self.wait_for("running")
        cancelled = plain(self.send(b"\x1b", b"fixture-model"))
        self.assertIn("└─ Interrupted", cancelled)
        self.assertNotIn("└─ Done", cancelled)
        self.send(b"continue\r", b"fixture-model")
        self.assertEqual(self.requests()[-1]["content"], "continue")
        shell_pid = int((self.root / "running").read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(shell_pid, 0)  # Check that Bash was reaped without sending a signal.
        self.quit_chat()

    def test_command_preview_preserves_lines_and_enter_denies(self):
        frame = self.send(b"preview\r", b"[y/N]")
        preview = frame.partition(b"Bash command")[2]
        self.assertRegex(preview, rb"echo first.*\n.*check this.*\n.*echo last > greeting\.txt")
        self.assertNotIn(b"\x1b[95m", frame)
        self.assertIn(b"Allow once?", preview)
        self.send(b"\r", b"fixture-model", new_prompt=True)
        self.assertIn("Permission denied", self.requests()[1]["content"])
        self.assertFalse((self.root / "greeting.txt").exists())
        self.quit_chat()

    def test_write_preview_separates_path_and_contents(self):
        frame = self.send(b"allow\r", b"Allow once?")
        preview = frame.partition(b"Write file")[2]
        self.assertRegex(preview, rb"result\.txt[^\n]*\n[\s\S]*changed")
        self.assertNotIn(b'"content":', frame)
        self.send(b"n\r", b"fixture-model", new_prompt=True)
        self.assertFalse((self.root / "result.txt").exists())
        self.quit_chat()

    def test_queued_y_and_bracketed_paste_cannot_grant_approval(self):
        self.send(b"propose\r", b"Esc stop")
        self.wait_for("waiting")
        self.send(b"y\r", b"1 queued")
        (self.root / "release").touch()
        self.send(b"", b"Allow once?")
        frame = self.send(b"\x1b[200~yes\r\x1b[Z\x1b[201~\r", b"ask before changes", new_prompt=True)
        self.assertNotIn(b"auto edits", frame)
        self.assertFalse((self.root / "result.txt").exists())
        self.assertIn("Permission denied", self.requests()[1]["content"])
        self.assertEqual(self.requests()[-1]["content"], "y")
        self.quit_chat()

    def test_explicit_approval_applies_once(self):
        self.send(b"allow\r", b"Allow once?")
        self.send(b"yes", b"Enter  Allow")
        self.assertIn(b"Allowed once", self.send(b"\r", b"fixture-model", new_prompt=True))
        self.assertEqual((self.root / "result.txt").read_text(), "changed")
        self.send(b"allow\r", b"Allow once?")
        self.send(b"n\r", b"tok/s")
        self.assertIn("Permission denied", self.requests()[-1]["content"])
        self.quit_chat()


if __name__ == "__main__":
    unittest.main()
