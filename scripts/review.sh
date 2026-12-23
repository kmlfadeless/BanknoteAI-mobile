#!/bin/sh
# Every quality and security check that does not run the tests (`make review`). All of them run, also after one that
# failed. Exit code: 1 when lint or the secret scan failed, else 0. The quality report and known vulnerabilities are
# advisory, as in CI: shown, and named at the end, but they fail nothing. Changes no file.
set -u
cd "$(dirname "$0")/.." || exit 1
sh scripts/image.sh || exit 1
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are
ROOT=$(pwd -W 2>/dev/null || pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

# shellcheck disable=SC2329  # called through start
check() { docker run --rm -v "$ROOT:/app:ro" "$@"; }
start() {  # start <name> <command ...>: in the background, its output and exit code kept
  name=$1
  shift
  { "$@" > "$out/$name" 2>&1; echo "$?" > "$out/$name.exit"; } &
}
start lint check --network none banknoteai-mobile-test sh scripts/check.sh lint
start secrets sh scripts/secrets.sh all
start report check --network none banknoteai-mobile-test sh scripts/check.sh report
start audit check banknoteai-mobile-test sh scripts/check.sh audit
wait

failed=0
summary=""
for part in lint:blocking secrets:blocking report:advisory audit:advisory; do
  name=${part%%:*} kind=${part#*:}
  code=$(cat "$out/$name.exit")
  printf '\n#### %s (%s)\n' "$name" "$kind"
  cat "$out/$name"
  if [ "$code" = 0 ]; then result=ok; else
    result="failed (exit code $code)"
    [ "$kind" = advisory ] || failed=1
  fi
  summary="$summary$name ($kind): $result
"
done
printf '\n#### Summary\n%s' "$summary"
exit "$failed"
