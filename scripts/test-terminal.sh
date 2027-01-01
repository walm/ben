#!/bin/sh
# Run the terminal tests against a compiled Ben. Set BEN_TEST_BINARY to test
# another build. Arguments go to `blood test`, such as a file or a test name.
set -eu
cd "$(dirname "$0")/../tests"
if ! command -v blood >/dev/null 2>&1; then
  printf "Blood is not on your PATH. Install Blood 0.0.24 or add its bin directory to PATH.\n" >&2
  exit 1
fi
BEN_TEST_BINARY=${BEN_TEST_BINARY:-$PWD/../ben}
if [ ! -x "$BEN_TEST_BINARY" ]; then
  printf 'No Ben executable at %s. Run ./scripts/build.sh first.\n' "$BEN_TEST_BINARY" >&2
  exit 1
fi
mkdir -p build
blood pkg fetch
blood build -o build/fixture
BEN_TEST_FIXTURE=$PWD/build/fixture
# Blood cannot see that ./ben changed, so never reuse an earlier result.
BLOOD_NO_VERDICT_CACHE=1
export BEN_TEST_BINARY BEN_TEST_FIXTURE BLOOD_NO_VERDICT_CACHE
exec blood test --show-output "$@"
