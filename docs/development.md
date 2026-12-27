# Development

Start with the [build requirements](getting-started.md#build-from-source). Run these commands from the repository root. Tests use temporary workspaces and fixtures. You do not need a live provider account.

## Check the Blood package

```sh
blood pkg fetch
blood check
blood lint
blood test
blood test --release
blood build -o ben
```

The package pins Blood 0.0.24 and embeds [BloodJS](https://github.com/bona-sh/bloodjs) for [code mode](code-mode.md). `blood guide` covers syntax and ownership, `blood guide std` shows standard library signatures and `blood guide list` lists available topics.

## Exercise the compiled binary

The Python standard-library tests use a pseudo-terminal and a simulated provider to check input, command completion, resizing and status updates. They also cover local code mode, external editors, file references and MCP configuration.

```sh
python3 tests/codemode.py
python3 tests/terminal.py
python3 tests/live.py
python3 tests/external_editor.py
python3 tests/mentions.py
python3 tests/mcp.py
```

The optional provider and protocol suite uses Node.js as its test runner. It checks browser callbacks, signed identities, concurrent refresh, revocation, provider protocols, streaming, permissions, workers and session recovery using synthetic credentials and loopback sockets.

```sh
node --test tests/*.mjs
```

## Package for the current host

```sh
./scripts/package.sh
```

The script writes a native archive and SHA-256 checksum under `dist/`. The archive includes the executable, installer, README, guides and [BloodJS license](LICENSE.bloodjs). It stays local until you publish it.

[All guides](README.md)
