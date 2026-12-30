# Ben

Ben is a terminal coding agent written in [Blood](https://blood-lang.org/). Ask it to explain a codebase, review a diff or implement a change. By default, Ben asks before running a shell command or editing a file.

## Get started

Install [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24) and Clang 16 or newer. From the repository root, build Ben and sign in with ChatGPT.

```sh
./scripts/build.sh
./ben login
./ben --read-only
```

Try asking **How does Ben decide which actions need approval?** Type `/help` for commands or `/q` to exit. Restart with `./ben` to allow changes.

[Installation and API keys](docs/getting-started.md) · [All guides](docs/README.md) · [Development](https://github.com/walm/ben/blob/main/DEVELOPMENT.md)

Inspired by [Neo](https://neoharness.dev/) and [Pi](https://github.com/earendil-works/pi/tree/main/packages/codemode).
