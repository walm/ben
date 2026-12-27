#!/bin/sh
# Install the native binary from this checkout or an unpacked release.
set -eu
cd "$(dirname "$0")"
prefix=${PREFIX:-"$HOME/.local"}
case "$prefix" in
  /*) ;;
  *) echo "Use an absolute PREFIX" >&2; exit 1 ;;
esac
# Accept the old --code-mode flag for scripts. Code mode is built in.
case "${1-}" in
  ""|--code-mode) ;;
  *) echo "Usage: ./install.sh [--code-mode]" >&2; exit 1 ;;
esac
if [ ! -x ./ben ]; then
  echo "Missing native binary. Run ./scripts/build.sh or unpack a release." >&2
  exit 1
fi
version=$(./ben --version)
version=${version#Ben }
case "$version" in
  ""|*[!0-9.]*) echo "Unexpected Ben version" >&2; exit 1 ;;
esac
root="$prefix/libexec/ben"
target="$root/$version"
link="$prefix/bin/ben"
if [ -e "$link" ] || [ -L "$link" ]; then
  case "$(readlink "$link" || true)" in
    "$root"/*/ben) ;;
    *) echo "An unrelated executable already exists at $link" >&2; exit 1 ;;
  esac
fi
mkdir -p "$prefix/bin" "$root"
if [ -L "$target" ] || [ -L "$target/ben" ] || [ -L "$target/LICENSE.bloodjs" ]; then
  echo "Refusing a symbolic link under $target" >&2
  exit 1
fi
mkdir -p "$target"
install -m 644 docs/LICENSE.bloodjs "$target/LICENSE.bloodjs"
install -m 755 ./ben "$target/ben"
ln -sfn "$target/ben" "$link"
printf 'Installed Ben %s at %s\n' "$version" "$link"
