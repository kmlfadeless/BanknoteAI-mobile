"""The rules of the release workflow (.github/workflows/release.yml): what starts a build, what publishes, and which
build cache may be used. Plain text checks: the test image has no YAML parser."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
CODE = "\n".join(line for line in WORKFLOW.splitlines() if not line.lstrip().startswith("#"))


def step(start: str) -> str:
    """The workflow's step that contains `start`, up to the next step or job."""
    [found] = [s for s in re.split(r"\n(?=      - |  \w+:\n)", CODE) if start in s]
    return found


def test_only_a_version_tag_or_a_run_by_hand_starts_a_build():
    triggers = CODE.split("\non:\n")[1].split("\npermissions:")[0]
    assert triggers.split() == ["push:", "tags:", '["v*"]', "workflow_dispatch:"]


def test_only_a_pushed_version_tag_publishes():
    publish = CODE.split("\n  publish:\n")[1]
    assert "    if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')\n" in publish


def test_nothing_is_published_without_the_checks_and_the_scan_of_the_whole_history():
    assert "\n  checks:\n    uses: ./.github/workflows/checks.yml\n" in CODE
    assert "    needs: [checks, apk]\n" in CODE.split("\n  publish:\n")[1]
    checks = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    secrets = checks.split("\n  secrets:\n")[1].split("\n  test:\n")[0]
    assert "fetch-depth: 0" in secrets and "sh scripts/secrets.sh history" in secrets
    assert "continue-on-error" not in checks


def test_only_main_saves_the_build_cache():
    assert "uses: actions/cache@" not in CODE  # it would also save, under the tag
    assert "if: github.ref == 'refs/heads/main' && " in step("uses: actions/cache/save@")


def test_the_cache_is_used_only_for_the_same_build_inputs():
    restore = step("uses: actions/cache/restore@")
    assert "restore-keys" not in restore  # an older cache keeps outdated compiled packages
    for path in ("buildozer.spec", "ci/build.Dockerfile", "ci/build-apk.sh"):
        assert f"'{path}'" in restore and (ROOT / path).is_file()


def test_the_cached_folder_holds_no_signing_material():
    script = (ROOT / "scripts/build-apk.sh").read_text(encoding="utf-8")
    assert '-v "$keystore:/keystore/upload.jks:ro"' in script and '-v "$cache:/cache"' in script
    build = (ROOT / "ci/build-apk.sh").read_text(encoding="utf-8")
    assert "env -u KEYSTORE_PASSWORD -u KEY_PASSWORD buildozer" in build  # the build itself never sees them
    assert "work=$(mktemp -d)" in build and '--out "$work/signed.apk"' in build  # signed outside /cache
