#!/bin/sh
# Builds the image of the tests and the code checks (seconds when nothing changed). CI has built it already, with its
# layer cache, and sets TEST_IMAGE_READY=1.
set -eu
cd "$(dirname "$0")/.."
[ "${TEST_IMAGE_READY:-}" = 1 ] || docker build --quiet -t banknoteai-mobile-test -f ci/test.Dockerfile . > /dev/null
