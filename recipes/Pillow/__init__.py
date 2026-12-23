"""Pillow for the APK, newer than python-for-android's own recipe (11.3.0), which has known security holes: APNG
(CVE-2026-112399), EXIF in PNG (CVE-2026-96643), JPEG (CVE-2026-112403). Remove this folder once the release in
p4a.branch (buildozer.spec) has at least this version. The version is also in pyproject.toml, for the tests."""

from pythonforandroid.recipes.Pillow import PillowRecipe


class NewerPillowRecipe(PillowRecipe):
    version = "13.0.0"
    url = "https://files.pythonhosted.org/packages/source/p/pillow/pillow-{version}.tar.gz"
    sha256sum = "cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510"
    # The original's patch keeps setup.py away from the libraries of the build computer; Pillow has a setting for it.
    patches = []
    extra_build_args = ["--config-setting", "platform-guessing=disable"]
    depends = ["jpeg", "freetype"]  # not png: Pillow reads PNG itself, and the old libpng would only lie in the APK

    def get_recipe_env(self, arch, **kwargs):
        """The original gives the folders as "libraries:headers", which only its patched setup.py understands."""
        env = super().get_recipe_env(arch, **kwargs)
        for name in ("JPEG_ROOT", "FREETYPE_ROOT", "HARFBUZZ_ROOT", "ZLIB_ROOT"):
            libraries, headers = env.pop(name).split(":")
            env["LDFLAGS"] = f"{env.get('LDFLAGS', '')} -L{libraries}"
            env["CFLAGS"] = f"{env.get('CFLAGS', '')} -I{headers}"
        jpeg = self.get_recipe("jpeg", self.ctx).get_build_dir(arch.arch)
        env["CFLAGS"] += f" -I{jpeg}/src"  # since libjpeg-turbo 3.1; jconfig.h stays in the build folder
        env["PKG_CONFIG"] = "no-pkg-config"  # it would find the build computer's libraries
        return env


recipe = NewerPillowRecipe()
