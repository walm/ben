#!/bin/sh
# Keep the full tool set, including BloodJS, in one size-optimized binary.
set -eu
cd "$(dirname "$0")/.."
blood pkg fetch

# Full LTO uses Apple's linker on macOS and requires LLD on Linux.
lto=full
if [ "$(uname -s)" = Linux ] && ! command -v ld.lld >/dev/null 2>&1; then
  lto=off
fi
blood build --release --opt=z --lto="$lto" -o ben
printf 'Ben executable: %s bytes\n' "$(wc -c < ben | tr -d ' ')"
