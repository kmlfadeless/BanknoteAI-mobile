# Repository standards

Apply these instructions only to this repository: the Android app of BanknoteAI, written in Python with Kivy and
built with Buildozer and python-for-android. Reuse existing tools and workflows where they meet the requirements. Add
missing checks with tools suited to the stack.

## Standard Make commands

Maintain a Makefile at the repository root. Declare command targets as `.PHONY` and reuse the scripts in `scripts/`.
Document each command in the README. The app has no local services, so there are no `start`, `stop` and `restart`.

- `make test` runs the automated unit and integration tests, offline, with a virtual display.
- `make review` runs all code quality and security checks listed below, without modifying files or rerunning the test
  suite.
- `make apk` builds the signed release APK, the same way as GitHub Actions.
- `make hooks` installs the pre-commit hooks.
- `make lock` updates `uv.lock` after a change in `pyproject.toml`.
- `make renovate-check` validates the Renovate configuration.
- `make keystore` and `make github-secrets` prepare the signing. Never run them, and never read `.env` or `keys/`,
  unless asked to.

Return a nonzero exit code when a required check or test fails. Commands must work from PowerShell and Git Bash on
Windows and from a Linux shell.

## Android app

- The app talks only to the website's `/api/` (`docs/mobile-app.md` of the BanknoteAI repository). Do not change what
  a call sends or expects without checking it against that repository. Installed older versions must keep working.
- Keep the application ID, the signing key and the sign-in link (`banknoteai://signed-in`): Android installs an update
  only over the same ID and key.
- Keep the permissions: `INTERNET`, and those the sign-in libraries add (`USE_BIOMETRIC`, `USE_FINGERPRINT` and
  androidx's own `DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`). `ci/build-apk.sh` lists them and stops at any other.
- A dependency update that adds a permission needs the owner's explicit approval before the list is extended. First
  explain the permission's purpose, its risks and what the customer notices, then ask. Do not leave such an update out
  by yourself, and do not restrict it in Renovate for good because of the permission.
- `buildozer.spec` names the exact version of every package in the APK. Packages also listed in `pyproject.toml` have
  the same version there; Pillow has that of `recipes/Pillow`. A test compares them.
- Everything with a `.py` file in it that is not part of the app must be in `source.exclude_dirs` of `buildozer.spec`.
- No network call, no decoding and no file reading on Kivy's or Android's main thread. A late answer must reach only
  the chat, the page and the sign-in it was asked for.
- pyjnius picks among Java methods of one name by itself: for a number it may take `short` or `long` instead of `int`.
  Call a method that has only one version, such as `Bundle.putInt`.
- After a lost answer the app asks the server what happened. It never sends anything again by itself.
- Fonts have few symbols: use an icon of the Material Icons font instead of a character such as a check mark.
- Check layouts at 360 dp width, also with a system font of 130 %.
- Tests make no call to the internet, the website or a paid provider.

## Automated checks

- Configure linting, static analysis and type checking for Python, shell scripts and workflows.
- Check for duplicated code, dead code and excessive complexity.
- Use Gitleaks for secret scanning. Audit dependencies for known vulnerabilities.
- Maintain unit and integration tests. Add a regression test for each bug fix.
- Share check commands and configuration between local development and CI.

## Pre-commit hooks

- Keep the version-controlled hooks in `.pre-commit-config.yaml`.
- Run linting and Gitleaks on staged changes before every commit.
- Keep full test suites, slow analysis and network-dependent checks in CI.

## GitHub Actions

- Run Gitleaks on the full Git history with redacted output. Fetch the full history for this job and block the
  publication of an APK on failure.
- Run all applicable checks on pull requests and pushes to the default branch, and before an APK is published.
- Fail CI on lint, type, test or secret-detection failures. Document which other findings block CI and surface
  advisory results in the workflow summary.
- Minimize pipeline time without reducing coverage. Avoid duplicate runs, cancel superseded PR checks and parallelize
  independent jobs where it saves time.
- Cache Docker layers using the lockfile and build inputs. Use the Android build cache only for the same build inputs.
- Preserve the release conditions: only a pushed tag `v<version>` that equals `__version__` publishes. Never cancel a
  release or publication.

## Dependency updates

- Use Renovate for all supported dependencies, Docker images and GitHub Actions. Keep its configuration in the
  repository and validate it after each change.
- Group related dependencies. Schedule regular updates weekly.
- Prioritize security fixes: open them immediately, outside the regular schedule.
- Require manual approval before starting regular major upgrades, and for everything that only an APK build can test.
- Merge only after CI passes, security fixes included. Disable automerge. CI builds no APK: run `make apk` before
  merging a change of `buildozer.spec`, `recipes/`, `ci/build.Dockerfile` or `ci/build-apk.sh`.

## Python

- Use uv for dependency management. Maintain `pyproject.toml` and commit `uv.lock`.
- Use Docker for reproducible development and CI. Install from the same lockfile in both environments with
  `uv sync --locked`. Verify the image builds and runs.
- The APK is the exception: python-for-android installs its packages itself, from the versions in `buildozer.spec` and `recipes/`.

## Documentation

- Update affected documentation in the same change as the code or configuration.
- Keep setup, hook installation, checks, tests and CI instructions accurate.
- Verify documented commands and examples whenever they change.
