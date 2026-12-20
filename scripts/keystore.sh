#!/usr/bin/env bash
# Once: makes the upload key keys/banknoteai.jks with keytool in Docker; keytool asks for the passwords.
# Keep a copy of the file and the passwords somewhere safe.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -e keys/banknoteai.jks ]; then
    echo "keys/banknoteai.jks already exists" >&2
    exit 1
fi
mkdir -p keys
MSYS_NO_PATHCONV=1 docker run --rm -it -v "$(pwd -W 2>/dev/null || pwd)/keys:/keys" eclipse-temurin:17-jre \
    keytool -genkeypair -keystore /keys/banknoteai.jks -storetype PKCS12 -alias banknoteai \
    -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=BanknoteAI"
echo "Made keys/banknoteai.jks (alias banknoteai). Now copy .env.example to .env and fill in the passwords."
