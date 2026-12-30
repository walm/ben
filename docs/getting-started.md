# Getting started

Ben runs on macOS with Apple silicon and on Linux hosts supported by Blood. The current directory becomes Ben's workspace. You can try it in the source checkout before installing it.

## Build from source

Install [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24) and Clang 16 or newer. Put Git, Bash and curl on your `PATH`. ChatGPT sign-in also uses `openssl` to verify ID tokens.

Run these commands from the root of the Ben checkout.

```sh
./scripts/build.sh
./ben --help
./ben tools
```

The build script uses Git to fetch the BloodJS revision pinned in `package.lock` and compiles a size-optimized executable. Code mode is built in. You can [try a local script](code-mode.md#run-a-script) before signing in.

To try fullscreen chat without an account, run `./ben --demo` and send `tasks` or `approvals`. See the [offline demo guide](terminal.md#try-it-offline) for more examples.

## Install Ben

Use `./ben` in the checkout, or install it to run `ben` from any project. The remaining guides assume `ben` is on your `PATH`.

```sh
./install.sh
export PATH="$HOME/.local/bin:$PATH"
ben --version
```

The installer puts a link in `~/.local/bin`. Set `PREFIX` to an absolute path for another location, such as `PREFIX="$HOME/tools" ./install.sh`. The same installer works from an unpacked native archive for your platform. To use the build directly for one shell session, run `export PATH="$PWD:$PATH"` in the checkout instead.

## Sign in with ChatGPT

Run `ben login` and choose an eligible ChatGPT account, such as Plus or Pro, in your browser. Grant permission to use your ChatGPT plan. Availability depends on your plan and workspace policy. If you prefer a provider key, skip to [API keys](#api-keys).

Ben saves `chatgpt` as the default provider and selects the first visible model in your account's catalog. Check the selection with `ben model`. Use `ben model --list` to see available names, then `ben model NAME` to save a different one.

```sh
ben login --no-browser   # Print the link and wait for the local callback
ben login status         # List accounts and key sources offline
ben login --new-account  # Register another account on this machine
ben login --account 2    # Reauthorize account 2 and make it active
ben --account 1 -p "Explain the last change"
ben logout               # Revoke the active ChatGPT session and sign out
ben logout --account 2   # Sign out of a specific account
```

Open the sign-in link on the same machine within five minutes. Ben uses [OpenAI's public client flow](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) with PKCE and a temporary callback on `127.0.0.1`. It verifies the signed identity and checks the granted permissions. If you signed in without granting plan access, run `ben login` again. Review [usage and connected apps](https://chatgpt.com/settings/usage) in ChatGPT.

Ben refreshes tokens automatically. A chat and its research workers keep the selected account even if you sign in elsewhere. Requests use the [Responses API](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) with `store: false`. Plan requests never fall back to API keys or use custom endpoints. To use an API key for a particular request, select its provider explicitly.

## API keys

Run `ben login openai`, `ben login anthropic`, `ben login gemini` or `ben login openrouter` to save a key and select that provider. Paste the key at the hidden prompt or pipe it from a secret manager through stdin. Use `ben logout openai` or the corresponding provider name to remove the saved key. Provider environment variables override saved keys.

| Provider | API key environment variable | Default model |
| --- | --- | --- |
| `openai` (initial default) | `OPENAI_API_KEY` | `gpt-4.1` |
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-sonnet-4-6` |
| `gemini` | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` |
| `openrouter` | `OPENROUTER_API_KEY` | `openai/gpt-4.1` |

Flags (`--provider`, `-m`) override environment variables (`BEN_PROVIDER`, `BEN_MODEL`), which override saved settings. Use `ben --provider anthropic model claude-sonnet-4-6` to save a provider and model together. `--no-config` skips saved preferences and still allows credential lookup.

For a compatible server, pass `--api-base` or set `BEN_API_BASE` to the root including the version prefix. Use a tool-capable model. Custom endpoints use only `BEN_API_KEY`, which can be unset for a local server. Use HTTPS for remote endpoints.

```sh
ben --provider openai --api-base http://127.0.0.1:8080/v1 -m local-model --read-only -p "List the entry points"
```

Ben sends credentials and request bodies to curl over stdin. The OpenAI and OpenRouter adapters use [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). Gemini uses the [OpenAI-compatible endpoint](https://ai.google.dev/gemini-api/docs/openai). Anthropic uses [Messages](https://platform.claude.com/docs/en/api/messages/create).

## Where credentials live

Ben stores credentials in plaintext in `~/.ben/auth.json` with owner-only permissions (`0600`). Set `BEN_HOME` to an absolute directory to relocate Ben's data. Keep that directory outside shared and version-controlled folders.

Signing out of ChatGPT clears access, refresh and ID tokens. Ben retains the host ID, registration and account label for future sign-ins. If Ben cannot confirm revocation, disconnect it in ChatGPT Settings.

## Ask your first question

From the project you want to explore, check your setup offline and start with read-only access. The model can inspect files. File contents it reads can go to your provider.

```sh
ben doctor
ben --read-only -p "Where does this project handle permissions?"
```

For an interactive session, run `ben`. Type `/help` to see the available commands or `/q` to exit. You can enable file tools, code mode and research workers together with `ben --files --code-mode --subagents`.

[Terminal guide](terminal.md) · [Tools and approvals](tools.md) · [All guides](README.md)
