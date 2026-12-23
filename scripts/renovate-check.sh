#!/bin/sh
# Checks .github/renovate.json5 with Renovate's own validator (`make renovate-check`). `latest`, as the hosted app.
set -eu
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are
docker run --rm --pull always --network none -v "$(pwd -W 2>/dev/null || pwd)/.github:/work/.github:ro" -w /work \
    ghcr.io/renovatebot/renovate:latest renovate-config-validator --strict --no-global .github/renovate.json5
