# Commands for the app: from PowerShell, cmd or Git Bash on Windows (Git for Windows needed), or any Linux shell.
# Docker is needed for all of them. The work is in scripts/, run with Git Bash on Windows.
ifeq ($(OS),Windows_NT)
# Git Bash (not WSL's bash). ProgramW6432: the 64-bit Program Files, also when make itself is 32-bit.
BASH := "$(or $(ProgramW6432),$(ProgramFiles))/Git/bin/bash.exe"
else
BASH := bash
endif

.PHONY: help test review hooks hooks-run lock renovate-check apk keystore github-secrets

# The list of commands. Printed by make itself, so it also works in cmd.exe.
help:
	$(info make test             The tests, offline, with a virtual display)
	$(info make review           Every code quality and security check, without the tests; changes no file)
	$(info make hooks            Install the pre-commit hooks for this clone, once; needs uv on this machine)
	$(info make hooks-run        Run the hooks on all files)
	$(info make lock             Update uv.lock after a change in pyproject.toml; ARGS="--upgrade-package requests")
	$(info make renovate-check   Validate the Renovate configuration; needs the network)
	$(info make apk              Build the signed release APK with the key from .env)
	$(info make keystore         Once: make the upload key)
	$(info make github-secrets   Send the signing values from .env to the GitHub secrets)
	@exit 0

# The signed release APK, built as in GitHub Actions but signed with the key from .env: dist/banknoteai-<version>.apk
apk:
	$(BASH) scripts/build-apk.sh

# The tests, with a virtual display and no network.
test:
	$(BASH) scripts/test.sh

# Lint, types, duplicates, secrets (these fail it), then the quality report and known vulnerabilities (advisory).
review:
	$(BASH) scripts/review.sh

# The git hooks: linting and Gitleaks on the staged changes before every commit.
hooks:
	$(BASH) scripts/hooks.sh install

hooks-run:
	$(BASH) scripts/hooks.sh all

# uv in Docker, no local uv needed. Existing versions are kept unless ARGS asks for an upgrade.
lock:
	$(BASH) scripts/lock.sh $(ARGS)

renovate-check:
	$(BASH) scripts/renovate-check.sh

# Once: makes the upload key keys/banknoteai.jks (asks for the passwords). Keep a copy of it somewhere safe.
keystore:
	$(BASH) scripts/keystore.sh

# Sends the signing values from .env to the GitHub secrets the release build uses.
github-secrets:
	$(BASH) scripts/github-secrets.sh
