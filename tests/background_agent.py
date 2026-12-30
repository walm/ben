"""Check agent-initiated background jobs using a fake provider and isolated tmux."""

import json
from pathlib import Path
import shlex
import shutil
import sys
import unittest

import fullscreen
import terminal


def mock_curl():
    line = next(s for s in sys.stdin if s.startswith("data-binary = "))
    request = json.loads(json.loads(line.split(" = ", 1)[1]))
    with open("requests.jsonl", "a") as log:
        print(json.dumps(request), file=log)

    def call(name, **args):
        tool = dict(id=name, type="function", function=dict(name=name, arguments=json.dumps(args)))
        return dict(role="assistant", content=None, tool_calls=[tool])

    last = request["messages"][-1]
    if last["role"] == "tool":
        if last["tool_call_id"] == "bash":
            if "fixture-stdout" in last["content"]:
                reply = "Foreground complete."
            else:
                reply = "Launch accepted." if "Background task #1" in last["content"] else "Launch declined."
        else:
            reply = "Log request received."
        message = dict(role="assistant", content=reply)
    elif last["content"] == "launch job":
        message = call("bash", command="bash job.sh", background=True)
    elif last["content"] == "run in foreground":
        message = call("bash", command="bash job.sh")
        message["content"] = "Running the check."
    elif last["content"] == "chat while running":
        message = dict(role="assistant", content="Still available.")
    elif "Background task #1" in last["content"] or last["content"] == "read local job":
        message = call("task_output", id=1)
    else:
        message = dict(role="assistant", content="Unexpected request.")

    finish = "tool_calls" if "tool_calls" in message else "stop"
    print(json.dumps(dict(choices=[dict(message=message, finish_reason=finish)],
                          usage=dict(prompt_tokens=20, completion_tokens=5))))
    sys.stdout.write("200")


@unittest.skipUnless(shutil.which("tmux"), "requires tmux")
class BackgroundAgentTest(unittest.TestCase):
    tmux = fullscreen.FullscreenTest.tmux
    flags = fullscreen.FullscreenTest.flags
    start = fullscreen.FullscreenTest.start
    send = fullscreen.FullscreenTest.send
    wait = fullscreen.FullscreenTest.wait
    quit = fullscreen.FullscreenTest.quit

    def setUp(self):
        fixture = terminal.TerminalTest.fixture(self, "--no-session", read_only=False)
        fixture["env"]["PATH"] += ":/bin:/usr/bin"
        root = Path(fixture["cwd"])
        command = shlex.join([sys.executable, str(Path(__file__).resolve()), "--mock-curl"])
        (root / "curl").write_text(f"#!/bin/sh\nexec {command}\n")
        # Markers live in the script so they cannot leak via the tool arguments.
        (root / "job.sh").write_text(
            "echo started >> started\n"
            # Split the UTF-8 bytes of a check mark across the handoff.
            "printf 'fixture-stdout\\n\\342\\234'\n"
            "for i in {1..1000}; do [ -f release ] && break; /bin/sleep .02; done\n"
            "[ -f release ] || exit 91\n"
            "printf '\\223\\n'\n"
            # The first marker must survive beyond the 8 KiB sidebar preview.
            "printf '%01024d\\n' {1..10}\n"
            "printf '\\033[95mfixture-stderr\\n' >&2\n")
        self.start(fixture)
        self.addCleanup((root / "release").touch)

    def requests(self):
        return [json.loads(row) for row in (self.root / "requests.jsonl").read_text().splitlines()]

    def propose(self, *, foreground=False):
        self.send("run in foreground\r" if foreground else "launch job\r")
        self.wait("Bash command" if foreground else "Background Bash", "bash job.sh", "Allow? [y/a/N]")
        self.assertFalse((self.root / "started").exists())

    def test_completion_wakes_agent_without_disclosing_logs_or_consuming_draft(self):
        self.propose()
        self.send("y\r")
        # This response must be possible before the job has finished.
        self.wait("Launch accepted.", "fixture-stdout", "tok/s")
        initial, launch = self.requests()
        tools = {item["function"]["name"]: item["function"]["parameters"] for item in initial["tools"]}
        self.assertEqual(tools["bash"]["properties"]["background"]["type"], "boolean")
        self.assertNotIn("background", tools["bash"]["required"])
        result = launch["messages"][-1]
        self.assertEqual(result["role"], "tool")
        self.assertIn("Background task #1", result["content"])

        self.send("unfinished draft")
        self.wait("unfinished draft")
        (self.root / "release").touch()
        self.wait("Log request received.", "unfinished draft", "tok/s")
        requests = self.requests()
        self.assertEqual(len(requests), 4)
        notification, output = requests[2:]
        self.assertIn("Background task #1 finished", notification["messages"][-1]["content"])
        self.assertNotIn("unfinished draft", json.dumps(requests))
        tools = {item["function"]["name"]: item["function"]["parameters"] for item in notification["tools"]}
        self.assertEqual(tools["task_output"]["properties"]["id"]["type"], "integer")
        result = output["messages"][-1]
        self.assertEqual(result["tool_call_id"], "task_output")
        self.assertGreater(len(result["content"]), 8192)
        self.assertNotIn("\x1b", result["content"])
        for marker in ("fixture-stdout", "fixture-stderr"):
            self.assertNotIn(marker, json.dumps(requests[:3]))
            self.assertIn(marker, result["content"])
        self.send("\x15")
        self.quit()

    def test_denial_never_starts_background_bash(self):
        self.propose()
        self.send("\r")
        self.wait("Launch declined.", "tok/s")
        self.quit()
        self.assertFalse((self.root / "started").exists())
        self.assertIn("Permission denied", self.requests()[1]["messages"][-1]["content"])

    def test_promoted_foreground_bash_keeps_running_and_notifies_agent_once(self):
        self.propose(foreground=True)
        self.send("y\r")
        self.wait("Ctrl+B", "fixture-stdout")
        self.assertEqual(len(self.requests()), 1)

        # The command is blocked waiting for release. Ctrl+B must return a
        # task ID to the agent without submitting the partly written draft.
        self.send("chat while running\x02")
        self.wait("Launch accepted.", "chat while running", "Ctrl+X", "tok/s")
        _, launch = self.requests()
        result = launch["messages"][-1]
        self.assertEqual(result["tool_call_id"], "bash")
        self.assertIn("Background task #1", result["content"])
        self.send("\r")
        self.wait("Still available.", "Ctrl+X", "tok/s")

        self.send("draft during completion")
        self.wait("draft during completion")
        (self.root / "release").touch()
        self.wait("Log request received.", "draft during completion", "tok/s")
        self.send("\x15")
        self.quit()
        self.assertEqual((self.root / "started").read_text(), "started\n")
        requests = self.requests()
        self.assertEqual(len(requests), 5)
        self.assertEqual(requests[2]["messages"][-1]["content"], "chat while running")
        self.assertNotIn("draft during completion", json.dumps(requests))
        notification, output = requests[-2:]
        self.assertIn("Background task #1 finished", notification["messages"][-1]["content"])
        result = output["messages"][-1]
        self.assertEqual(result["tool_call_id"], "task_output")
        self.assertIn("fixture-stdout\n✓\n", result["content"])
        for marker in ("fixture-stdout", "fixture-stderr"):
            self.assertNotIn(marker, json.dumps(requests[:-1]))
            self.assertEqual(result["content"].count(marker), 1)

    def test_ctrl_b_cannot_approve_a_pending_foreground_command(self):
        self.propose(foreground=True)
        self.send("\x02\r")
        self.wait("Launch declined.", "tok/s")
        self.quit()
        self.assertFalse((self.root / "started").exists())
        self.assertIn("Permission denied", self.requests()[1]["messages"][-1]["content"])

    def test_foreground_agent_bash_still_returns_output_directly_without_ctrl_b(self):
        self.propose(foreground=True)
        self.send("y\r")
        self.wait("fixture-stdout")
        (self.root / "release").touch()
        view = self.wait("Foreground complete.", "tok/s", absent=("Ctrl+B", "Background task #1"))
        for reply, count in (("Running the check.", 25), ("Foreground complete.", 50)):
            self.assertEqual(view.count(reply), 1)
            self.assertRegex(view.split(reply)[1], rf"^\n  ⧉  \d\d:\d\d  ·  Done in \S+  ·  {count} tokens")
        self.quit()
        _, finished = self.requests()
        for item in finished["messages"]:
            self.assertTrue({"timestamp", "elapsed_ms", "turn_tokens", "original_prompt"}.isdisjoint(item))
        result = finished["messages"][-1]
        self.assertEqual(result["tool_call_id"], "bash")
        self.assertIn("fixture-stdout", result["content"])
        self.assertIn("fixture-stderr", result["content"])

    def test_stop_notifies_agent_and_preserves_partial_log_without_a_second_run(self):
        self.propose()
        self.send("a\r")
        self.wait("Launch accepted.", "fixture-stdout", "Ctrl+X", "tok/s")
        self.send("\x18")
        self.wait("Stopped", "Log request received.", "tok/s")
        _, _, notification, output = self.requests()
        self.assertIn("Stopped", notification["messages"][-1]["content"])
        self.assertNotIn("fixture-stdout", json.dumps(notification))
        result = output["messages"][-1]
        self.assertEqual(result["tool_call_id"], "task_output")
        self.assertIn("Stopped", result["content"])
        self.assertIn("fixture-stdout", result["content"])
        self.assertNotIn("fixture-stderr", result["content"])
        self.quit()
        self.assertEqual((self.root / "started").read_text(), "started\n")

    def test_task_output_cannot_read_user_started_job(self):
        (self.root / "private.sh").write_text("echo private-local-output\n")
        self.send("/bg bash private.sh\r")
        self.wait("private-local-output", "Done in")
        self.send("read local job\r")
        self.wait("Log request received.", "tok/s")
        requests = self.requests()
        self.assertEqual(len(requests), 2)
        self.assertNotIn("private-local-output", json.dumps(requests))
        result = requests[-1]["messages"][-1]
        self.assertEqual(result["tool_call_id"], "task_output")
        self.assertIn("No agent background task", result["content"])
        self.quit()


if __name__ == "__main__":
    if sys.argv[1:] == ["--mock-curl"]:
        mock_curl()
    else:
        unittest.main()
