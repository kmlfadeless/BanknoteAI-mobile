#!/bin/sh
# The tests, with a virtual display and no network (`make test`, CI).
# Usage: sh scripts/test.sh [pytest arguments]
set -eu
cd "$(dirname "$0")/.."
sh scripts/image.sh
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are
[ "$#" -eq 0 ] || set -- xvfb-run -a -s "-screen 0 1080x1920x24" python -m pytest -q -p no:cacheprovider "$@"
docker run --rm --network none -v "$(pwd -W 2>/dev/null || pwd):/app:ro" banknoteai-mobile-test "$@"
