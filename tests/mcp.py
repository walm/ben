"""Exercise MCP configuration in a temporary Ben home, without a network."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import terminal


BEN = os.getenv("BEN_TEST_BINARY", terminal.BEN)
CHAT = [BEN, "--no-session", "--provider", "openai", "-m", "fixture-model"]
ADD = ["add", "--transport", "http", "spara", "https://spara.page/mcp"]


class McpTest(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.config = self.root / "config" / "mcp.json"
        self.options = dict(cwd=self.root, env=dict(
            HOME=project.name, BEN_HOME=str(self.config.parent), PATH=project.name,
            TERM="xterm-256color", NO_COLOR="1", DOCS_TOKEN="fixture-secret"))
        # Neither saving nor reloading a definition should start a server or curl.
        for name in ["curl", "local server"]:
            executable = self.root / name
            executable.write_text("#!/bin/sh\n: > invoked\nexit 1\n")
            executable.chmod(0o700)

    def tearDown(self):
        self.assertFalse((self.root / "invoked").exists())

    def cli(self, *args, ok=True, flags=()):
        result = subprocess.run([BEN, *flags, "mcp", *args], input="", capture_output=True,
                                text=True, timeout=5, **self.options)
        self.assertEqual(result.returncode == 0, ok, (args, result.stdout, result.stderr))
        self.assertNotIn("fixture-secret", result.stdout + result.stderr)
        return result.stdout.strip()

    def test_http_add_list_and_remove(self):
        self.cli(*ADD)
        self.cli("add", "--transport", "http", "--bearer-env", "DOCS_TOKEN",
                 "docs", "https://example.org/mcp")
        self.assertEqual(self.cli("servers").splitlines(), ["docs", "spara"])
        self.assertEqual(self.cli("list"), self.cli("servers"))
        self.assertNotIn("fixture-secret", self.config.read_text())
        servers = json.loads(self.config.read_text())["mcpServers"]
        self.assertEqual(servers["spara"]["url"], ADD[-1])
        self.assertEqual(servers["docs"]["bearer_env"], "DOCS_TOKEN")
        original = self.config.read_bytes()
        self.cli("add", "--transport", "http", "spara", "https://example.org", ok=False)
        self.assertEqual(self.config.read_bytes(), original)
        self.cli("remove", "spara")
        self.assertEqual(self.cli("servers"), "docs")
        self.cli("remove", "spara", ok=False)

    def test_stdio_argv_and_lazy_reload(self):
        command = str(self.root / "local server")
        args = ["--stdio", "two words", "", "--verbose"]
        self.cli("add", "--transport", "stdio", "local", "--", command, *args)
        self.cli(*ADD)
        server = json.loads(self.config.read_text())["mcpServers"]["local"]
        self.assertEqual(server["command"], command)
        self.assertEqual(server["args"], args)
        refreshed = self.cli("reload")
        self.assertIn("local", refreshed)
        self.assertIn("spara", refreshed)
        selected = self.cli("refresh", "local")
        self.assertIn("local", selected)
        self.assertNotIn("spara", selected)
        self.cli("reload", "missing", ok=False)

    def test_open_chat_sees_external_changes_and_can_add(self):
        send, quit_chat, _ = terminal.TerminalTest.terminal(self, dict(args=CHAT, **self.options))

        def chat(line):
            output = send(line + b"\r", b"fixture-model", new_prompt=True)
            return output.partition(terminal.RESTORED)[2].partition(terminal.EDITING)[0]

        self.cli(*ADD)
        self.assertIn(b"spara", chat(b"/mcp reload"))
        send(b"/mcp tools sp\t", b"/mcp tools spara")
        send(b"\x03", b"fixture-model", new_prompt=True)
        chat(b"/mcp add --transport http docs https://example.org/mcp")
        self.assertIn(b"docs", chat(b"/mcp servers"))
        self.cli("remove", "spara")
        updated = chat(b"/mcp refresh")
        self.assertIn(b"docs", updated)
        self.assertNotIn(b"spara", updated)
        menu = send(b"/mcp tools ", b"/mcp tools docs")
        self.assertNotIn(b"spara", menu)
        send(b"\x03", b"fixture-model", new_prompt=True)
        quit_chat()

    def test_restricted_and_piped_commands_cannot_change_configuration(self):
        for flag in ["--read-only", "--sandbox", "--no-config"]:
            self.cli(*ADD, flags=[flag], ok=False)
            self.assertFalse(self.config.exists())
        result = subprocess.run(CHAT, input="/mcp " + " ".join(ADD) + "\n/q\n",
                                capture_output=True, text=True, timeout=5, check=True, **self.options)
        self.assertIn("--yes", result.stderr)
        self.assertFalse(self.config.exists())

        self.config.parent.mkdir(exist_ok=True)
        (self.config.parent / "settings.json").write_text('{"sandbox":true}')
        self.cli("add", "local", "--", "server", "--no-config", "--help", ok=False)
        self.assertFalse(self.config.exists())

    def test_reload_reports_invalid_definitions_without_showing_private_fields(self):
        self.cli(*ADD)
        cfg = json.loads(self.config.read_text())
        cfg["mcpServers"]["broken"] = {"url": "https://example.org/mcp?token=fixture-secret"}
        self.config.write_text(json.dumps(cfg))
        self.cli("reload", ok=False)
        self.assertIn("spara", self.cli("reload", "spara"))
        self.cli("remove", "broken")
        self.assertIn("spara", self.cli("refresh"))

    def test_reject_invalid_server_without_creating_a_config(self):
        for args in [
            ("--transport", "http", "s", "http://example.org/mcp"),
            ("--transport", "http", "s", "https://example.org/mcp?token=fixture-secret"),
            ("--transport", "http", "s", "not-a-url"),
            ("--transport", "http", "s", "https://user@example.org/mcp"),
            ("--transport", "http", "../bad", "https://example.org/mcp"),
            ("--transport", "http", "--bearer-env", "invalid-var", "s", "https://example.org"),
            ("--transport", "stdio", "s", "--"),
            ("--transport", "stdio", "--bearer-env", "TOKEN", "s", "command"),
            ("--transport", "unknown", "s", "https://example.org/mcp"),
        ]:
            with self.subTest(args=args):
                self.cli("add", *args, ok=False)
                self.assertFalse(self.config.exists())


if __name__ == "__main__":
    unittest.main()
