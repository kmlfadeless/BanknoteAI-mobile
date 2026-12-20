# Commands for the app: from PowerShell, cmd or Git Bash on Windows (Git for Windows needed), or any Linux shell.
# Docker is needed for all of them. The work is in scripts/, run with Git Bash on Windows.
ifeq ($(OS),Windows_NT)
# Git Bash (not WSL's bash). ProgramW6432: the 64-bit Program Files, also when make itself is 32-bit.
BASH := "$(or $(ProgramW6432),$(ProgramFiles))/Git/bin/bash.exe"
else
BASH := bash
endif

.PHONY: apk test keystore github-secrets

# The signed release APK, built as in GitHub Actions but signed with the key from .env: dist/banknoteai-<version>.apk
apk:
	$(BASH) scripts/build-apk.sh

# The tests, with a virtual display and no network.
test:
	$(BASH) scripts/test.sh

# Once: makes the upload key keys/banknoteai.jks (asks for the passwords). Keep a copy of it somewhere safe.
keystore:
	$(BASH) scripts/keystore.sh

# Sends the signing values from .env to the GitHub secrets the release build uses.
github-secrets:
	$(BASH) scripts/github-secrets.sh
