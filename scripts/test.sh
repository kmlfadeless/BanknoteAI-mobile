#!/usr/bin/env bash
# The tests, with a virtual display and no network.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -t banknoteai-mobile-test -f ci/test.Dockerfile .
MSYS_NO_PATHCONV=1 docker run --rm --network none -v "$(pwd -W 2>/dev/null || pwd):/app:ro" -e HOME=/tmp \
    banknoteai-mobile-test
