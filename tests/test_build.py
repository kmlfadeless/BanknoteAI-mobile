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


def pinned(packages) -> dict[str, str]:
    return dict(package.split("==") for package in packages if "==" in package)


def test_the_tests_use_the_package_versions_of_the_apk():
    listed = setting("requirements").split(",")
    assert {p for p in listed if "==" not in p} == {"python3", "pillow", "pyjnius", "android"}  # recipes
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    apk, computer = pinned(listed), pinned(project["dependencies"])
    assert set(computer) - set(apk) == {"pillow"}
    assert all(apk.get(name, wanted) == wanted == version(name) for name, wanted in computer.items())


def test_only_the_app_is_in_the_apk():
    left_out = set(setting("source.exclude_dirs").split(","))
    assert {"tests", "scripts", "ci", ".github", "keys", "dist", ".venv", ".venv-hooks"} <= left_out
    code = {path.relative_to(ROOT).parts[0] for path in ROOT.glob("*/**/*.py")}
    assert code - left_out == {"banknoteai"}
