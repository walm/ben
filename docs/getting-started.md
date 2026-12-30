# Getting started

Ben works in the directory where you start it. Use a ChatGPT account or a provider API key. To try it without signing in, run `ben --demo` after installation.

## Install Ben

On an Apple silicon Mac or Linux (x86-64 or ARM64), run:

```sh
curl -fsSL https://ben.walm.dev/install.sh | sh
```

The [installer](install.sh) downloads the latest [GitHub release](https://github.com/walm/ben/releases/latest), checks its SHA-256 checksum and installs `ben` in `~/.local/bin`. Run it again to update. No compiler or `sudo` needed.

If your shell can’t find `ben`, add this line to your shell profile and run it in your current terminal:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

## Build from source

If you prefer to compile Ben, install [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24), Clang 16+, Git, Bash and curl.

```sh
git clone https://github.com/walm/ben.git
cd ben
./scripts/build.sh
./install.sh
```

## Sign in with ChatGPT

Run `ben login` with OpenSSL installed. Open the link on this computer and grant access to your ChatGPT plan. Availability depends on your plan and workspace policy. Prefer a key? [Choose an API provider](#api-keys).

## Ask your first question

Open a terminal in your project and run `ben`. Try:

```text
Where does this app start? Show me the files involved.
```

Ben can read files and send their contents to your provider. By default, it asks before editing files or running commands. Use `ben --read-only` for inspection only.

- Type `@` to select a file or `/help` to see commands.
- Use `/diff` to review file edits and `/undo` to revert them. Bash changes aren’t tracked.
- Quit with `/q`. Run `ben -c` in the same project to continue.

## API keys

Run `ben login openai`, substituting your provider below. Paste the key at the hidden prompt or pipe it from a secret manager. Environment variables override saved keys. Use `ben logout openai` to remove a saved key.

| Provider | Environment variable |
| --- | --- |
| `openai` | `OPENAI_API_KEY` |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `gemini` | `GEMINI_API_KEY` |
| `openrouter` | `OPENROUTER_API_KEY` |

For a compatible server, use a tool-capable model and include the API version in the URL. Custom endpoints use only `BEN_API_KEY`, which can be unset locally. Use HTTPS for remote servers.

```sh
ben --provider openai --api-base http://127.0.0.1:8080/v1 -m local-model
```

## Accounts and models

| To… | Run |
| --- | --- |
| Check your setup | `ben doctor` |
| List accounts and key sources | `ben login status` |
| Print the sign-in link without launching a browser | `ben login --no-browser` |
| Add another ChatGPT account | `ben login --new-account` |
| Use account 2 for this chat | `ben --account 2` |
| Sign out of account 2 | `ben logout --account 2` |
| List models or save a default | `ben model --list` or `ben model NAME` |

`--provider` and `-m` override `BEN_PROVIDER` and `BEN_MODEL`, which override saved settings. `--no-config` skips saved preferences but still looks up credentials.

## Where credentials live

Ben stores credentials in plaintext in `~/.ben/auth.json` with owner-only permissions. Set `BEN_HOME` to an absolute path to move Ben’s data. Keep it outside shared or version-controlled folders.

Run `ben logout` to sign out of ChatGPT. If Ben can’t confirm revocation, disconnect it in [ChatGPT settings](https://chatgpt.com/settings/usage).

[Terminal guide](terminal.md) · [Tools and approvals](tools.md) · [All guides](README.md)
