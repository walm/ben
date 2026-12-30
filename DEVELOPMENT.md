# Development

Start with the [build requirements](docs/getting-started.md#build-from-source). Run these commands from the repository root. Tests use temporary workspaces and fixtures. You do not need a live provider account.

## Check the Blood package

```sh
blood pkg fetch
blood check
blood lint
blood test
blood test --release
blood build -o ben
```

The package pins Blood 0.0.24 and embeds [BloodJS](https://github.com/bona-sh/bloodjs) for [code mode](docs/code-mode.md). `blood guide` covers syntax and ownership, `blood guide std` shows standard library signatures and `blood guide list` lists available topics.

## Exercise the compiled binary

The Python standard-library tests use a pseudo-terminal and a simulated provider to check input, command completion, resizing and status updates. They also cover local code mode, external editors, file references and MCP configuration.

The fullscreen and background suites use isolated tmux servers to inspect the terminal grid, check process cleanup and test the floating help pane. Install tmux to run those cases. The agent tests simulate a provider locally and verify completion notifications and log access. The copy suite captures OSC 52 in a private terminal and leaves the system clipboard untouched. For a manual check, run `./ben --demo` and try the [scripted prompts](docs/terminal.md#try-it-offline). Use a normal fullscreen session for [background Bash](docs/terminal.md#background-commands).

```sh
python3 tests/codemode.py
python3 tests/changes.py
python3 tests/compaction.py
python3 tests/terminal.py
python3 tests/fullscreen.py
python3 tests/copy_text.py
python3 tests/restart.py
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

The script writes a native archive and SHA-256 checksum under `dist/`. The archive includes the executable, installer, README, guides and [BloodJS license](docs/LICENSE.bloodjs). It stays local until you publish it.

## Cut a release

1. Set the same `X.Y.Z` version in `package.blood` and `VERSION` in `main.blood`. Commit and push the changes to `main`.
2. In GitHub Actions, choose **Release → Run workflow** on `main` to test the builds without publishing. Check the three artifacts.
3. Tag the tested commit and push only that tag. For example, for version `0.2.0`:

```sh
git tag -a v0.2.0 -m "Ben 0.2.0" HEAD  # Run on the tested commit
git push origin v0.2.0
```

The [release workflow](.github/workflows/release.yml) checks the tag against both the package and executable versions. After all builds pass, it publishes a GitHub Release with generated notes, native archives and SHA-256 checksums for Apple silicon Macs and Linux (x86-64 and ARM64). When updating Blood, update the three compiler archive digests in the workflow too.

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
