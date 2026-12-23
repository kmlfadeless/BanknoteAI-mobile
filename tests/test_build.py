"""What goes into the APK (buildozer.spec): the same package versions as in the tests, and only the app's own code."""

import re
import tomllib
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = (ROOT / "buildozer.spec").read_text(encoding="utf-8")


def setting(name: str) -> str:
    [value] = re.findall(rf"^{re.escape(name)} = (.*)$", SPEC, re.M)
    return value


def recipe_version(name: str) -> str:
    [value] = re.findall(r'^    version = "(.*)"$', (ROOT / "recipes" / name / "__init__.py").read_text(), re.M)
    return value


def pinned(packages) -> dict[str, str]:
    return dict(package.split("==") for package in packages if "==" in package)


def test_the_tests_use_the_package_versions_of_the_apk():
    listed = setting("requirements").split(",")
    assert {p for p in listed if "==" not in p} == {"python3", "pillow", "android"}  # recipes
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    apk, computer = pinned(listed), pinned(project["dependencies"])
    assert set(computer) - set(apk) == {"pillow"}
    assert computer["pillow"] == recipe_version("Pillow")
    assert all(apk.get(name, wanted) == wanted == version(name) for name, wanted in computer.items())


def test_the_apk_has_the_safe_pillow_of_the_recipes_here():
    """python-for-android's own recipe is older than the fixes of CVE-2026-112399, -96643 and -112403. The last one
    needs libjpeg-turbo 3, so that must not come without the new Pillow."""
    assert setting("p4a.local_recipes") == "./recipes"
    assert int(recipe_version("Pillow").split(".")[0]) >= 13 and recipe_version("jpeg")
    build = (ROOT / "ci/build-apk.sh").read_text(encoding="utf-8")
    assert "In the APK: $library" in build  # what was really packaged is compared with the recipes
    workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "'recipes/**/*.py'" in workflow  # no build cache of other recipes


def test_the_build_stops_at_a_permission_that_is_not_allowed():
    """Libraries add permissions: androidx.credentials the two for fingerprints, androidx.core the app's own."""
    assert setting("android.permissions") == "INTERNET"
    build = (ROOT / "ci/build-apk.sh").read_text(encoding="utf-8")
    [allowed] = re.findall(r"<<PERMISSIONS\n(.*?)\nPERMISSIONS", build, re.S)
    app = f"{setting('package.domain')}.{setting('package.name')}"
    assert allowed.split("\n") == ["android.permission.INTERNET", "android.permission.USE_BIOMETRIC",
                                   "android.permission.USE_FINGERPRINT",
                                   f"{app}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"]
    assert '[ "$found" = "$wanted" ]' in build


def test_only_the_app_is_in_the_apk():
    left_out = set(setting("source.exclude_dirs").split(","))
    assert {"tests", "scripts", "ci", "recipes", ".github", "keys", "dist", ".venv", ".venv-hooks"} <= left_out
    code = {path.relative_to(ROOT).parts[0] for path in ROOT.glob("*/**/*.py")}
    assert code - left_out == {"banknoteai"}
