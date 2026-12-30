# Ben

Ben is a terminal coding agent written in [Blood](https://blood-lang.org/). Ask it to explain a codebase, review a diff or implement a change. By default, Ben asks before running a shell command or editing a file.

## Get started

Install the latest release on an Apple silicon Mac or Linux (x86-64 or ARM64):

```sh
curl -fsSL https://ben.walm.dev/install.sh | sh
```

The [installer](https://github.com/walm/ben/blob/main/docs/install.sh) verifies the SHA-256 checksum and installs to `~/.local/bin` without `sudo`. If `ben` isn’t found, run `export PATH="$HOME/.local/bin:$PATH"`.

```sh
ben login
ben --read-only
```

Try asking **Where does this app start?** Type `/help` for commands or `/q` to exit. Restart with `ben` to allow changes.

[Installation and API keys](docs/getting-started.md) · [All guides](docs/README.md) · [Development](https://github.com/walm/ben/blob/main/DEVELOPMENT.md)

Inspired by [Neo](https://neoharness.dev/) and [Pi](https://github.com/earendil-works/pi/tree/main/packages/codemode).
