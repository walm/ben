#!/bin/sh
# Download a verified release, then use its bundled per-user installer.
set -eu

fetch() {
    curl -q --proto '=https' -fsSL --retry 3 "$@"
}

main() {
    case "$(uname -s)-$(uname -m)" in
        Darwin-arm64) platform=darwin-arm64 ;;
        Linux-x86_64) platform=linux-x86_64 ;;
        Linux-aarch64|Linux-arm64) platform=linux-aarch64 ;;
        *) echo 'Ben supports Apple silicon Macs and Linux on x86-64 or ARM64.' >&2; exit 1 ;;
    esac

    releases=https://github.com/walm/ben/releases
    latest=$(fetch -o /dev/null -w '%{url_effective}' "$releases/latest")
    tag=${latest##*/}
    if ! printf '%s\n' "$tag" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$'; then
        echo 'Could not determine the latest Ben release.' >&2
        exit 1
    fi

    name="ben-${tag#v}-$platform"
    archive="$name.tar.gz"
    url="$releases/download/$tag/$archive"
    tmp=$(mktemp -d "${TMPDIR:-/tmp}/ben.XXXXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    cd "$tmp"
    printf 'Downloading Ben %s for %s…\n' "$tag" "$platform"
    fetch -o "$archive" "$url"
    fetch -o "$archive.sha256" "$url.sha256"
    if command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum "$archive")
    else
        actual=$(shasum -a 256 "$archive")
    fi
    if [ "$actual" != "$(cat "$archive.sha256")" ]; then
        echo 'Ben checksum mismatch. Nothing installed.' >&2
        exit 1
    fi

    tar -xzf "$archive"
    sh "$name/install.sh"
    bin="${PREFIX:-$HOME/.local}/bin"
    case ":$PATH:" in
        *":$bin:"*) ;;
        *) printf 'Add %s to your PATH to run ben.\n' "$bin" ;;
    esac
    printf 'Run ben login to sign in, or ben --demo to try it offline.\n'
}

# When piped to sh, wait for the full function before changing anything.
main
