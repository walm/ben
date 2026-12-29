"""Exercise ChatGPT summary panels with a gated, offline Responses stream."""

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


def mock_curl():
    line = next(s for s in sys.stdin if s.startswith("data-binary = "))
    request = json.loads(json.loads(line.split(" = ", 1)[1]))
    with open("requests.jsonl", "a") as log:
        print(json.dumps(request), file=log)

    def emit(kind, **fields):
        print("data:", json.dumps(dict(type="response." + kind, **fields)), end="\n\n", flush=True)

    if request["input"][-1]["content"] == "unsupported":
        if "summary" in request.get("reasoning", {}):
            print(json.dumps(dict(error=dict(param="reasoning.summary", message="Unsupported"))))
            return sys.stdout.write("400")
        message = dict(type="message", role="assistant", content=[dict(type="output_text", text="Fallback.")])
        emit("completed", response=dict(status="completed", output=[message]))
        return sys.stdout.write("\n200")

    item = dict(type="reasoning", id="rs_1", summary=[], encrypted_content="private-ciphertext",
                signature="private-signature")
    emit("output_item.added", item=item)
    emit("reasoning_text.delta", item_id="rs_1", delta="private-reasoning")
    summary = "\n".join(f"progress-{i:02}" for i in range(1, 13))
    emit("reasoning_summary_text.delta", item_id="rs_1", summary_index=0, delta=summary)
    deadline = time.monotonic() + 8
    while not Path("release").exists() and time.monotonic() < deadline:
        time.sleep(.01)

    # The completed item repeats the streaming preview. Show it only once.
    item["summary"] = [dict(type="summary_text", text=summary)]
    emit("reasoning_summary_text.done", item_id="rs_1", summary_index=0, text=summary)
    emit("output_item.done", item=item)
    message = dict(type="message", role="assistant", phase="final_answer", content=[])
    emit("output_item.added", item=message)
    emit("output_text.delta", delta="FixtureDone.")
    message["content"] = [dict(type="output_text", text="FixtureDone.")]
    emit("output_item.done", item=message)
    emit("completed", response=dict(status="completed", output=[item, message]))
    sys.stdout.write("\n200")


class ThinkingTest(unittest.TestCase):
    def fixture(self, *extra):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        root = Path(home.name)
        auth = root / ".ben" / "auth.json"
        auth.parent.mkdir(mode=0o700)
        account = dict(client_id="fixture", subject="fixture", access_token="fixture",
                       scope="chatgpt.tokens.use.direct", expires_at=4102444800)
        auth.write_text(json.dumps(dict(active=1, accounts=[account])))
        auth.chmod(0o600)
        curl = root / "curl"
        command = shlex.join([sys.executable, str(Path(__file__).resolve()), "--mock-curl"])
        curl.write_text(f"#!/bin/sh\nexec {command}\n")
        curl.chmod(0o700)
        env = dict(PATH=home.name, HOME=home.name, TERM="xterm-256color")
        args = [os.getenv("BEN_TEST_BINARY", terminal.BEN), "--no-config", "--no-session",
                "--provider", "chatgpt", "-m", "fixture-model", *extra]
        send, quit_chat, _ = terminal.TerminalTest.terminal(self, dict(args=args, cwd=root, env=env))
        return root, send, quit_chat

    def test_summary_collapses_without_hiding_or_repeating_the_answer(self):
        root, send, quit_chat = self.fixture()
        release = root / "release"
        self.addCleanup(release.touch)

        running = send(b"inspect\r", b"progress-12")
        self.assertIn(b"Thinking", running)
        self.assertIn(b"[2 lines collapsed]", running)
        self.assertIn(b"progress-03", running)
        self.assertNotIn(b"progress-02", running)
        release.touch()
        done = send(b"", b"fixture-model", new_prompt=True)
        tail = done.partition(b"[9 lines collapsed]")[2]
        self.assertIn(b"FixtureDone.", tail)
        self.assertEqual(re.findall(rb"progress-(\d+)", tail), [b"10", b"11", b"12"])
        self.assertIn(b"\x1b[2mprogress-12\x1b[0m", tail)
        before_answer = tail.partition(b"FixtureDone.")[0]
        self.assertGreater(before_answer.rfind(b"\x1b[0m"), before_answer.rfind(b"\x1b[2m"))
        expanded = send(b"\x0f", b"fixture-model")
        self.assertEqual(re.findall(rb"progress-(\d+)", expanded),
                         [f"{i:02}".encode() for i in range(1, 13)])
        output = running + done + expanded
        self.assertNotIn(b"private-", output)
        self.assertEqual(output.count(b"FixtureDone."), 1)
        requests = (root / "requests.jsonl").read_text().splitlines()
        self.assertEqual(len(requests), 1)
        self.assertEqual(json.loads(requests[0])["reasoning"]["summary"], "auto")
        quit_chat()

    def test_explicit_summary_rejection_retries_without_changing_effort(self):
        root, send, quit_chat = self.fixture("--effort", "medium")
        reply = send(b"unsupported\r", b"fixture-model", new_prompt=True)
        self.assertEqual(reply.count(b"Fallback."), 1)
        self.assertNotIn(b"HTTP 400", reply)
        self.assertNotIn(b"Thinking", reply)
        self.assertNotIn(b"Ctrl+O", reply)
        first, retry = map(json.loads, (root / "requests.jsonl").read_text().splitlines())
        self.assertEqual(first["reasoning"].pop("summary"), "auto")
        self.assertEqual(retry["reasoning"]["effort"], "medium")
        self.assertEqual(first, retry)
        quit_chat()


if __name__ == "__main__":
    if sys.argv[1:] == ["--mock-curl"]:
        mock_curl()
    else:
        unittest.main()
