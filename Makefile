# Commands for the app. On Windows run them from Git Bash; Docker is needed for all of them.
SHELL := bash
.PHONY: apk test keystore github-secrets

# The signed release APK, built as in GitHub Actions but signed with the key from .env: dist/banknoteai-<version>.apk
apk:
	./scripts/build-apk.sh

# The tests, with a virtual display and no network.
test:
	docker build -t banknoteai-mobile-test -f ci/test.Dockerfile .
	MSYS_NO_PATHCONV=1 docker run --rm --network none -v "$$(pwd -W 2>/dev/null || pwd):/app:ro" -e HOME=/tmp banknoteai-mobile-test

# Once: makes the upload key keys/banknoteai.jks (asks for the passwords). Keep a copy of it somewhere safe.
keystore:
	@test ! -e keys/banknoteai.jks || { echo "keys/banknoteai.jks already exists"; exit 1; }
	mkdir -p keys
	MSYS_NO_PATHCONV=1 docker run --rm -it -v "$$(pwd -W 2>/dev/null || pwd)/keys:/keys" eclipse-temurin:17-jre \
		keytool -genkeypair -keystore /keys/banknoteai.jks -storetype PKCS12 -alias banknoteai \
		-keyalg RSA -keysize 4096 -validity 10000 -dname "CN=BanknoteAI"

# Sends the signing values from .env to the GitHub secrets the release build uses.
github-secrets:
	./scripts/github-secrets.sh
