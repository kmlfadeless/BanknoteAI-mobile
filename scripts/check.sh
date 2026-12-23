#!/bin/sh
# The code checks, run INSIDE the test image (`make review`, CI) and, on staged files, by the pre-commit hooks
# (scripts/hooks.sh). Settings: pyproject.toml.
#   lint        blocking: the checks below, at the same time. No network.
#     ruff [file ...]       Ruff: mistakes, security, complexity, imports; the whole repository without files
#     shell [file ...]      ShellCheck
#     workflows             actionlint
#     duplicates            duplicated code in the app (Pylint R0801)
#     types                 mypy
#   report      advisory: complexity, module size, possibly unused code, shorter duplicates. Always exits 0. No network.
#   audit       known vulnerabilities of the packages in the image (needs the network). Exits 1 when there are any.
# Usage: sh scripts/check.sh lint|ruff|shell|workflows|duplicates|types|report|audit
set -eu
export PYLINTHOME=/tmp/pylint
CODE="banknoteai main.py"

section() { printf '\n== %s\n' "$1"; }
ruff_() { [ "$#" -gt 0 ] || set -- .; ruff check --no-cache --force-exclude "$@"; }
shell() { [ "$#" -gt 0 ] || set -- scripts/*.sh ci/*.sh; shellcheck "$@"; }
workflows() { actionlint .github/workflows/*.yml; }
# shellcheck disable=SC2086  # a list of paths
duplicates() { python -m pylint --disable=all --enable=R0801 --score=n "$@" $CODE; }
types() { python -m mypy --cache-dir=/tmp/mypy; }

case "${1:-}" in
  lint)
    out=$(mktemp -d)
    trap 'rm -rf "$out"' EXIT
    for check in ruff_ shell workflows duplicates types; do
      { if "$check" > "$out/$check" 2>&1; then echo 0; else echo 1; fi > "$out/$check.exit"; } &
    done
    wait
    failed=0
    for check in ruff_ shell workflows duplicates types; do
      section "$check"
      cat "$out/$check"
      if [ "$(cat "$out/$check.exit")" = 0 ]; then echo ok; else echo FAILED; failed=1; fi
    done
    exit "$failed"
    ;;
  ruff) shift; ruff_ "$@" ;;
  shell) shift; shell "$@" ;;
  workflows) workflows ;;
  duplicates) duplicates ;;
  types) types ;;
  report)
    section "Functions by cyclomatic complexity, rank C (11) and worse (Radon)"
    # shellcheck disable=SC2086
    radon cc $CODE -s -n C -o SCORE --total-average || true
    section "Largest modules (lines)"
    find banknoteai -name '*.py' -exec wc -l {} + | sort -rn | sed -n '2,8p'
    section "Possibly unused code (Vulture: check by hand, Kivy and Android call some of it)"
    vulture || true
    section "Shorter duplicates, from 4 lines (Pylint R0801)"
    duplicates --min-similarity-lines=4 || true
    ;;
  audit) pip-audit --progress-spinner off --desc off ;;
  *)
    echo "usage: sh scripts/check.sh lint|ruff|shell|workflows|duplicates|types|report|audit" >&2
    exit 2
    ;;
esac
