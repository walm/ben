#!/bin/sh
# Make a native release for the current host without publishing it.
set -eu
cd "$(dirname "$0")/.."
blood build -o ben
version=$(./ben --version)
name="ben-${version#Ben }-$(uname -s | tr '[:upper:]' '[:lower:]')-$(uname -m)"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/$name/runtime" "$stage/$name/docs" dist
cp ben README.md install.sh "$stage/$name/"
cp docs/*.md "$stage/$name/docs/"
cp runtime/codemode.mjs runtime/package.json runtime/package-lock.json "$stage/$name/runtime/"
COPYFILE_DISABLE=1 tar -czf "dist/$name.tar.gz" -C "$stage" "$name"
cd dist
if command -v shasum >/dev/null 2>&1; then
  shasum -a 256 "$name.tar.gz" > "$name.tar.gz.sha256"
else
  sha256sum "$name.tar.gz" > "$name.tar.gz.sha256"
fi
printf 'Packaged dist/%s.tar.gz\n' "$name"
