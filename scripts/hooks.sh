#!/bin/sh
# The pre-commit hooks (.pre-commit-config.yaml), run on this machine with uv: the locked tools in an environment of
# their own, .venv-hooks (without Kivy), so an editor's .venv is never touched.
#   install             create the environment and install the git hook (`make hooks`)
#   all                 run every hook on all files (`make hooks-run`)
#   <check> [file ...]  one check of scripts/check.sh: called by the hooks
set -eu
cd "$(dirname "$0")/.."
export UV_PROJECT_ENVIRONMENT=.venv-hooks
# An installed Python first, one that uv downloads only without it: Windows may block parts of a downloaded one.
export UV_PYTHON_PREFERENCE=system
unset VIRTUAL_ENV
run() { uv run --quiet --locked --only-group lint --only-group hooks "$@"; }

case "${1:-}" in
  install) run python -m pre_commit install --install-hooks ;;
  all) run python -m pre_commit run --all-files ;;
  *) run sh scripts/check.sh "$@" ;;
esac
