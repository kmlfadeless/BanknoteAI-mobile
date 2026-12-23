"""libjpeg-turbo for Pillow in the APK (linked into PIL/_imaging.so): python-for-android's own recipe has 2.0.1 of
2018. Its build steps fit this version too. Pillow before 13.0.0 must not be built with it (CVE-2026-112403)."""

from pythonforandroid.recipes.jpeg import JpegRecipe


class NewerJpegRecipe(JpegRecipe):
    version = "3.2.2"
    url = "https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/{version}/libjpeg-turbo-{version}.tar.gz"
    sha256sum = "6d47c2b56790451c118a7a5d6a905c7a0f0ca51ba7adeaf5321f576d95ed385a"


recipe = NewerJpegRecipe()
