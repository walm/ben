# Connecting Ben to external tools and editors

## Plugins

Create a disabled plugin with an empty prompt and skills folder, then activate it after editing.

```sh
ben plugins init checks
ben plugins info checks
ben plugins enable checks
ben plugins list
ben plugins disable checks
```

These actions also work with `/plugins` in chat. Activation changes take effect on the next prompt. Ben records each override by canonical plugin directory in `~/.ben/plugin-state.json` and leaves the manifest alone. CLI and chat changes both persist. `BEN_HOME` replaces `~/.ben` if set.

User plugins live under `~/.ben/plugins/NAME`. A project plugin under `.ben/plugins/NAME` takes precedence in trusted workspaces, including when disabled. You can trust a project once with `ben --trust plugins list` or persist trust with `ben trust`. Review the project's instructions and executable definitions before trusting it.

A plugin can bundle prompts, skills and MCP tools. A minimal `plugin.json` looks like this.

```json
{
  "enabled": false,
  "description": "Workspace checks",
  "prompt": "prompt.md",
  "skills_dir": "skills",
  "mcpServers": {
    "reports": {
      "command": "/absolute/path/to/your-server",
      "args": ["--stdio"]
    }
  }
}
```

Use plugin-relative paths for prompt text and skills. Ben skips paths that escape the plugin directory or traverse a symbolic link. Use `--pre-bash-hook` for executable command checks. Plugin activation alone cannot install a policy hook.

## MCP client

### Add and remove servers

```sh
ben mcp add --transport http spara https://spara.page/mcp
ben mcp add --transport http --bearer-env DOCS_MCP_TOKEN docs https://example.org/mcp
ben mcp add --transport stdio local -- /absolute/path/to/your-server --stdio
ben mcp servers
ben mcp remove local
```

Ben saves standalone servers in `~/.ben/mcp.json` or `$BEN_HOME/mcp.json`. Adding a duplicate name fails. Remove the old entry first to reuse its name. For plugin servers, edit the manifest or disable the plugin with `ben plugins disable NAME`.

Use the same commands in chat with `/mcp` in place of `ben mcp`. For stdio, put the program and its arguments after `--`. Quote paths containing spaces. For HTTP authentication, `--bearer-env` takes the **name** of a variable available to the Ben process. Ben reads the token when connecting. Keep secrets out of command arguments and chat history.

### Pick up changes in a running chat

```text
/mcp reload
/mcp reload spara
/mcp tools spara
```

`reload` (alias `refresh`) rereads the file and enabled plugins, validates the selected definitions, and shows each server's name and transport. Use `ben mcp reload` for the same check in a shell. Neither adding nor reloading starts local programs or contacts remote servers. To check connectivity and fetch the latest tools, run `/mcp tools NAME`. Each tool request opens a fresh connection.

Changes made from another terminal also take effect on the next prompt. Ben includes server names in the model instructions, omitting endpoints, program arguments and tokens. Tab completes server names after `/mcp tools `, `/mcp call ` and `/mcp reload `. Use `/mcp help` for syntax.

### File format and tool calls

You can also edit the file directly. Replace the example paths and address with your actual server configuration.

```json
{
  "mcpServers": {
    "local": {
      "command": "/absolute/path/to/your-server",
      "args": ["--stdio"]
    },
    "docs": {
      "url": "https://example.org/mcp",
      "bearer_env": "DOCS_MCP_TOKEN"
    }
  }
}
```

```sh
ben mcp servers
ben mcp tools local
ben mcp tools checks.reports
ben mcp call docs search '{"query":"installation"}'
```

In chat, enter the JSON directly without shell quotes. Server listing (`servers` or `list`) reads configuration only. The `tools` and `call` commands return the server's JSON result. If a listing includes `nextCursor`, pass it as the final argument to `ben mcp tools SERVER CURSOR`. Plugin servers use `PLUGIN.SERVER` names. Standalone definitions take precedence.

- **Local servers** run directly with the configured arguments, current workspace and Ben's restricted child environment. Use trusted absolute executable paths. Inspecting tools starts the server, so even listing tools can run arbitrary code. Allow 30 seconds per command.
- **Streamable HTTP** uses curl and accepts JSON or server-sent events. Use HTTPS for remote servers. Plain HTTP is limited to localhost and 127.0.0.1. URLs must omit user credentials, query strings and fragments. The optional `bearer_env` names an environment variable that Ben reads at invocation. Project manifests cannot designate bearer variables. Each HTTP request has a 30-second limit.
- **Access** is explicit. Ben can also use its Bash tool to invoke these commands if `ben` is on `PATH`. Normal shell approvals apply. Bash receives a filtered environment, so use the CLI directly for servers that rely on private environment variables. Ben disables direct MCP execution in read-only and sandbox modes. `--no-config` disables MCP.
- **Scope** covers `tools/list` and `tools/call`, with up to 256 KiB of argument JSON and 4 MiB per response. Server-initiated features such as sampling and elicitation are outside this client. See the [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) and [transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).

## Editor integration

First configure a provider or run `ben login` from your terminal. Configure an editor that supports [Agent Client Protocol v1](https://agentclientprotocol.com/protocol/v1/initialization) to start your Ben executable with the argument `acp`. For a restricted initial session, use `ben --read-only acp`. The process communicates using newline-delimited JSON-RPC on standard input and output.

Ben supports `initialize`, `session/new`, `session/prompt`, `session/update`, `session/request_permission` and `session/cancel`. The agent streams text and tool status. By default, the editor receives a separate approval request for each write and shell command. Only a matching single-use reply grants the request. With `--mode auto`, native workspace edits are automatic and Bash still requires approval. With `--mode full` or `--yes`, both run automatically. Cancellation stops further work and retains the conversation. Completed changes remain in the workspace.

Start the editor agent in the target directory when using `--trust`, `--mode auto`, `--mode full`, `--yes` or a pre-Bash hook. Sessions require an absolute `cwd` and use the local filesystem. Use `mcpServers: []` in session requests and configure external tools inside Ben. The agent refuses editor-provided server commands.

This version accepts text prompts up to a 1 MiB JSON line, runs one prompt at a time and keeps up to 32 independent sessions in memory for the life of the connection. Closing the editor connection discards these conversations. Configure authentication outside the protocol.

[All guides](README.md)
