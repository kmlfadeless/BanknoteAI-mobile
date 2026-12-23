#!/bin/sh
# Updates uv.lock after a change in pyproject.toml (`make lock`), with uv in Docker.
# Usage: sh scripts/lock.sh [uv lock arguments, e.g. --upgrade-package requests]
set -eu
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are
docker build --quiet --target uv -t banknoteai-mobile-uv -f ci/test.Dockerfile . > /dev/null
docker run --rm -v "$(pwd -W 2>/dev/null || pwd):/app" banknoteai-mobile-uv uv lock "$@"
