#!/usr/bin/env bash
# Sends the signing values from .env to the repository's GitHub secrets (with the GitHub CLI, `gh auth login`
# first): KEYSTORE_BASE64 (the keystore file), KEYSTORE_PASSWORD, KEY_ALIAS, KEY_PASSWORD. Values are never printed.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "No .env (see .env.example)" >&2; exit 1; }
declare -A values
while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    case "$line" in
        KEYSTORE_FILE=*|KEYSTORE_PASSWORD=*|KEY_ALIAS=*|KEY_PASSWORD=*) values[${line%%=*}]=${line#*=} ;;
    esac
done < .env
for name in KEYSTORE_FILE KEYSTORE_PASSWORD KEY_ALIAS KEY_PASSWORD; do
    [ -n "${values[$name]:-}" ] || { echo "$name is not set in .env" >&2; exit 1; }
done
[ -f "${values[KEYSTORE_FILE]}" ] || { echo "No keystore file at KEYSTORE_FILE" >&2; exit 1; }
base64 -w 0 "${values[KEYSTORE_FILE]}" | gh secret set KEYSTORE_BASE64
for name in KEYSTORE_PASSWORD KEY_ALIAS KEY_PASSWORD; do
    printf '%s' "${values[$name]}" | gh secret set "$name"
done
echo "Set: KEYSTORE_BASE64, KEYSTORE_PASSWORD, KEY_ALIAS, KEY_PASSWORD"
