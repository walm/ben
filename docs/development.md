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

The fullscreen and background suites use isolated tmux servers to inspect the terminal grid, check process cleanup and test the floating help pane. Install tmux to run those cases. The agent tests simulate a provider locally and verify completion notifications and log access. The copy suite captures OSC 52 in a private terminal and leaves the system clipboard untouched. For a manual check, run `./ben --demo` and try the [scripted prompts](terminal.md#try-it-offline). Use a normal fullscreen session for [background Bash](terminal.md#background-commands).

```sh
python3 tests/codemode.py
python3 tests/changes.py
python3 tests/terminal.py
python3 tests/fullscreen.py
python3 tests/copy_text.py
python3 tests/background.py
python3 tests/background_agent.py
python3 tests/promote.py
python3 tests/live.py
python3 tests/thinking.py
python3 tests/external_editor.py
python3 tests/mentions.py
python3 tests/mcp.py
```

The optional provider and protocol suite uses Node.js as its test runner. It checks browser callbacks, signed identities, concurrent refresh, revocation, provider protocols, streaming, permissions, workers and session recovery using synthetic credentials and loopback sockets.

```sh
node --test tests/*.mjs
```

## Package for the current host

`./scripts/build.sh` builds the small release executable. It uses `--release --opt=z` and full link-time optimization (LTO). On Linux, install `ld.lld` for full LTO. If it is missing, the script keeps size optimization and skips LTO. The plain `blood build -o ben` command above is quicker for development.

To package the optimized executable with the installer and guides, run

```sh
./scripts/package.sh
```

The script writes a native archive and SHA-256 checksum under `dist/`. The archive includes the executable, installer, README, guides and [BloodJS license](LICENSE.bloodjs). It stays local until you publish it.

## Preview the website

The landing page lives in `docs/index.html`. GitHub Pages builds the guides from the same Markdown files you see in the repository. To preview both locally, install Ruby and Bundler, then run this from the repository root.

```sh
source_dir="$PWD/docs"
(
  set -e
  cd "$(mktemp -d)"
  printf '%s\n' 'source "https://rubygems.org"' 'gem "github-pages", group: :jekyll_plugins' > Gemfile
  bundle config set --local path bundle
  bundle install
  PAGES_REPO_NWO=walm/ben bundle exec jekyll serve --source "$source_dir" --destination "$PWD/site"
)
```

Open [the local preview](http://127.0.0.1:4000/). The temporary directory holds the gems and generated files. Stop the server with Ctrl+C.

## Publish the website

1. In the `walm/ben` repository, open **Settings → Pages**. Set the [publishing source](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site) to **Deploy from a branch**, select `main` and `/docs`, then save.
2. Set the [custom domain](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site) to `ben.walm.dev` in Pages before changing DNS. Keep `docs/CNAME` in sync with this setting.
3. In the DNS zone for `walm.dev`, point the `ben` CNAME to `walm.github.io`. With Cloudflare, select **DNS only**.
4. Once GitHub validates the domain and issues a certificate, enable **Enforce HTTPS**. Check the homepage, setup instructions and guide links after deployment.

[All guides](README.md)
