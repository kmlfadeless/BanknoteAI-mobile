#!/usr/bin/env bash
# Builds the signed release APK in the build image: `make apk` locally, the same in GitHub Actions.
# Signing: KEYSTORE_FILE (the keystore's path), KEYSTORE_PASSWORD, KEY_ALIAS, KEY_PASSWORD from the environment;
# any of them not set there is read from .env (KEY=value lines, no quotes). Values are never printed.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
    while IFS= read -r line || [ -n "$line" ]; do
        line=${line%$'\r'}
        case "$line" in
            KEYSTORE_FILE=*|KEYSTORE_PASSWORD=*|KEY_ALIAS=*|KEY_PASSWORD=*)
                name=${line%%=*}
                [ -n "${!name:-}" ] || export "$name=${line#*=}" ;;
        esac
    done < .env
fi
for name in KEYSTORE_FILE KEYSTORE_PASSWORD KEY_ALIAS KEY_PASSWORD; do
    [ -n "${!name:-}" ] || { echo "$name is not set (see .env.example)" >&2; exit 1; }
done
[ -f "$KEYSTORE_FILE" ] || { echo "No keystore file at KEYSTORE_FILE" >&2; exit 1; }
keystore=$(cd "$(dirname "$KEYSTORE_FILE")" && { pwd -W 2>/dev/null || pwd; })/$(basename "$KEYSTORE_FILE")
app=$(pwd -W 2>/dev/null || pwd)
# Where the SDK, the NDK and the compiled recipes are kept between builds: a Docker volume, or a folder in CI.
cache=${BUILD_CACHE:-banknoteai-android-build}

mkdir -p dist
docker build -t banknoteai-android-build -f ci/build.Dockerfile .
MSYS_NO_PATHCONV=1 docker run --rm \
    -v "$app:/app:ro" -v "$app/dist:/app/dist" \
    -v "$keystore:/keystore/upload.jks:ro" \
    -v "$cache:/cache" \
    -e KEYSTORE_PASSWORD -e KEY_ALIAS -e KEY_PASSWORD \
    banknoteai-android-build
