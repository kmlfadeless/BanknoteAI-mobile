[app]
title = BanknoteAI
package.name = banknoteai
package.domain = dev.lozhkin
source.dir = .
source.include_exts = py,png,xml,ttf,txt
source.include_patterns = assets/*.png,assets/*.ttf,assets/*.txt
source.exclude_dirs = tests,bin,.buildozer,.github,.venv,.venv-hooks,ci,scripts,recipes,dist,keys,.idea
version.regex = __version__ = ["'](.*)["']
version.filename = %(source.dir)s/banknoteai/__init__.py
# python3 and android are built from python-for-android's own recipes, in the versions of its release below
# (p4a.branch); kivy and pyjnius too, in the versions here; pillow (shrinking photos before upload) from the newer recipe
# in recipes/. The others are plain Python packages that pip installs:
# without a version here it would take the newest one of the day. The app does not use chardet, filetype, six, setuptools:
# the recipes of kivy and pyjnius bring them. The same versions are in pyproject.toml, for the tests.
requirements = python3,kivy==2.3.2,pillow,pyjnius==1.9.0,android,requests==2.34.2,urllib3==2.8.1,certifi==2026.11.20,charset-normalizer==3.5.3,idna==3.22,tzdata==2026.6,chardet==7.7.0,filetype==1.2.0,six==1.17.0,setuptools==84.2.1
icon.filename = %(source.dir)s/assets/icon.png
presplash.filename = %(source.dir)s/assets/presplash.png
android.presplash_color = #f6f1e5
orientation = portrait
fullscreen = 0

# Only the internet: the camera app takes the photos (no camera permission), and from Android 10 the app needs no
# storage permission for its own photo entry.
android.permissions = INTERNET
android.api = 35
android.minapi = 29
# 64-bit phones only (nearly all with Android 10 or newer). A second architecture breaks python-for-android's shared
# pip environment on its second pass, and doubles the size.
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = False
# The sign-in link from the browser (banknoteai://signed-in) comes back to the running app.
android.manifest.intent_filters = intent_filters.xml
android.manifest.launch_mode = singleTask
# Links and the browser sign-in open in a tab inside the app (Custom Tabs); singleTask closes it when the sign-in
# link comes back. browser stays below 1.9: from there it needs android.api 36, which also changes how Android treats
# the app. The one-tap sign-in uses Credential Manager with Google's ID token option: newer versions of these three
# add permissions for fingerprints, which the app does not need.
android.gradle_dependencies = androidx.browser:browser:1.8.0,androidx.credentials:credentials:1.3.0,androidx.credentials:credentials-play-services-auth:1.3.0,com.google.android.libraries.identity.googleid:googleid:1.1.1
android.enable_androidx = True
android.release_artifact = apk
android.debug_artifact = apk
# Pinned, so a build does not change when python-for-android does (its recipes: Python 3.14.2).
p4a.branch = v2026.05.09
# Instead of its own: Pillow and libjpeg-turbo, whose versions there have known security holes; Kivy without a patch
# that no longer fits.
p4a.local_recipes = ./recipes

[buildozer]
# Overridden in the build image (BUILDOZER_BUILD_DIR, BUILDOZER_BIN_DIR), so the build stays out of the source.
build_dir = ./.buildozer
bin_dir = ./bin
log_level = 2
warn_on_root = 0
