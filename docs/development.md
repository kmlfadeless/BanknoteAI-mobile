# Checks, GitHub Actions and dependency updates

## Code checks

`make review` runs every check below at the same time, in the test image and with Gitleaks, and changes no file. The
settings are in `pyproject.toml`, the commands in `scripts/check.sh`; GitHub Actions and the git hooks run the same ones.

| Check | Tool | Result |
|---|---|---|
| Mistakes, security, import and style rules, complexity (at most 12) | Ruff | blocks |
| Types | mypy | blocks |
| Duplicated code (6 lines or more) | Pylint, only R0801 | blocks |
| Shell scripts | ShellCheck | blocks |
| Workflows | actionlint | blocks |
| Secrets: every commit, the staged and the changed files | Gitleaks, redacted | blocks |
| Complexity, module size, possibly unused code, shorter duplicates | Radon, Vulture, Pylint | advisory |
| Known vulnerabilities of the Python packages | pip-audit (needs the network) | advisory |

"Advisory" is shown and never fails anything: Kivy and Android call some methods that Vulture lists as unused, and
Pillow has the version of the python-for-android recipe, so a fix for it can only come with a new python-for-android
release. The app limits what Pillow opens to JPEG, PNG and WebP photos that the customer chose
(`banknoteai/photos.py`).

A made-up value in a test that Gitleaks takes for a secret is allowed one by one in `.gitleaks.toml`. A real one that
was committed must be revoked first; removing it from the history does not undo its publication.

## Pre-commit hooks

`make hooks` installs them for this clone (once; needs [uv](https://docs.astral.sh/uv/) and Docker or a native
Gitleaks). Before every commit they run Ruff, ShellCheck, actionlint and Gitleaks on the staged changes, with the
locked versions, in an environment of their own (`.venv-hooks`). `make hooks-run` runs them on all files. Types,
duplicates and the tests are left to `make review`, `make test` and GitHub Actions.

## GitHub Actions

| Workflow | When | What |
|---|---|---|
| `Checks` | pull request to `main`, push to `main` or `renovate/**`, and as part of a release | Two jobs side by side: Gitleaks over the full history; the tests and the code checks in one image |
| `Release APK` | tag `v*`, or by hand | `Checks` beside the build of the signed APK. A pushed version tag then publishes it, only if both succeeded |

- The secret scan, the tests and all blocking checks fail the run. The quality report and the vulnerabilities are on
  the run's summary page.
- A new push replaces the running checks of its pull request. Checks of `main` and releases are never cancelled.
- The test image's layers are cached by `uv.lock`, `pyproject.toml` and `ci/test.Dockerfile`; only `main` writes that
  cache. The Android build cache is described in the README ("A release").
- No check builds an APK: run `make apk` before merging a change of `buildozer.spec`, `ci/build.Dockerfile` or
  `ci/build-apk.sh`.

## Dependency updates

[Renovate](https://docs.renovatebot.com/) opens the pull requests (`.github/renovate.json5`, checked with
`make renovate-check`). It needs its GitHub app to be installed for this repository. Nothing is merged automatically.

| What | When |
|---|---|
| Security fixes | at once, outside the schedule and without approval |
| Python packages, tools, Docker images, GitHub Actions | on Mondays, at least 7 days after their release, grouped, opened once the checks passed |
| Major versions | after approval in the Dependency Dashboard (an issue of this repository) |
| python-for-android, Buildozer, Kivy, Pillow, the Android libraries, Python | after approval: only `make apk` can test them |

`buildozer.spec` and `pyproject.toml` name the same package versions, and a test compares them, so Renovate changes
both in one pull request.

By hand: change the version in `pyproject.toml` (and in `buildozer.spec`), then `make lock`. A package that only
others need: `make lock ARGS="--upgrade-package pygments"`.
