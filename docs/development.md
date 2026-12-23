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

"Advisory" is shown and never fails anything: Kivy and Android call some methods that Vulture lists as unused, and a
new vulnerability must not stop unrelated work. pip-audit knows the Python packages only, not the C libraries in the APK.

**Pillow** opens files the customer chose, limited to JPEG, PNG and (on a computer) WebP (`banknoteai/photos.py`). The
APK's comes from `recipes/Pillow` with libjpeg-turbo from `recipes/jpeg`; python-for-android's own recipes have Pillow
11.3.0 and libjpeg-turbo 2.0.1. What that meant for this app:

| Vulnerability, fixed in Pillow 13.0.0 | Pillow 11.3.0 in the APK |
|---|---|
| CVE-2026-112399, APNG: memory for the whole canvas before its size is checked | Reachable, when the photo is opened |
| CVE-2026-96643, EXIF in PNG: quadratic time | Reachable, when the photo is turned upright |
| CVE-2026-112403, JPEG: buffer overflow when decoding smaller | The app decodes that way, but the overflow needs libjpeg-turbo 3; 2.0.1 rejects such files |

So libjpeg-turbo 3 must never be built with a Pillow before 13.0.0. Still open in 13.0.0 is CVE-2026-137940 (`ImageMath`),
which the app does not use.

To change either version, set `version` and `sha256sum` in its recipe (Renovate proposes only the version; the build
stops until the checksum fits), for Pillow also `pyproject.toml` and `make lock`, then run `make apk`. Once
python-for-android has these versions itself, remove both recipes (and `p4a.local_recipes` with the last one).

**Kivy**: `recipes/kivy` is python-for-android's recipe without `no-ast-str.patch`. Kivy 2.3.2 contains that change, and
applying the patch again would silently undo it. Remove the folder once python-for-android's recipe is for Kivy 2.3.2 or
newer.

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
- No check builds an APK: run `make apk` before merging a change of `buildozer.spec`, `recipes/`, `ci/build.Dockerfile`
  or `ci/build-apk.sh`.

## Dependency updates

[Renovate](https://docs.renovatebot.com/) opens the pull requests (`.github/renovate.json5`, checked with
`make renovate-check`). It needs its GitHub app to be installed for this repository. Nothing is merged automatically.

| What | When |
|---|---|
| Security fixes | at once, outside the schedule and without approval |
| Python packages, tools, Docker images, GitHub Actions | on Mondays, at least 7 days after their release, grouped, opened once the checks passed |
| Major versions | after approval in the Dependency Dashboard (an issue of this repository) |
| python-for-android, Buildozer, Kivy, pyjnius, Pillow, libjpeg-turbo, the Android libraries, Python | after approval: only `make apk` can test them |

Some updates are held back in the configuration (`allowedVersions`); raise the limit when the reason is gone:

- `androidx.browser` stays below 1.9, which needs `android.api` 36.
- Python stays at 3.14 at most, the newest that Kivy 2.3.2 has packages for.

A library can add permissions to the app. `ci/build-apk.sh` lists the allowed ones, and the build stops at any other
difference. An update that adds one is neither left out nor held back in Renovate for that: the owner decides, knowing
its purpose, its risks and what the customer notices, and only then is the list extended. None of them makes Android ask the customer:

| Permission | From | Why |
|---|---|---|
| `INTERNET` | `buildozer.spec` | the website's API |
| `USE_BIOMETRIC`, `USE_FINGERPRINT` | `androidx.biometric`, through `androidx.credentials` 1.5 and newer | not used by the app itself |
| `<application ID>.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION` | `androidx.core` | defined by the app for itself: keeps other apps from sending to its receivers |

`buildozer.spec` and `pyproject.toml` name the same package versions, and a test compares them, so Renovate changes
both in one pull request.

By hand: change the version in `pyproject.toml` (and in `buildozer.spec`), then `make lock`. A package that only
others need: `make lock ARGS="--upgrade-package pygments"`.
