[app]
title = BanknoteAI
package.name = banknoteai
package.domain = dev.lozhkin
source.dir = .
source.include_exts = py,png,xml,ttf,txt
source.include_patterns = assets/*.png,assets/*.ttf,assets/*.txt
source.exclude_patterns = requirements-dev.txt
source.exclude_dirs = tests,bin,.buildozer,.github,.venv,ci,scripts,dist,keys,.idea
version.regex = __version__ = ["'](.*)["']
version.filename = %(source.dir)s/banknoteai/__init__.py
# Pinned: python-for-android builds each of these from its own recipe (pillow: shrinking photos before upload).
requirements = python3,kivy==2.3.1,requests,urllib3,certifi,charset-normalizer,idna,pillow,pyjnius,android,tzdata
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
# link comes back. The one-tap sign-in uses Credential Manager with Google's ID token option.
android.gradle_dependencies = androidx.browser:browser:1.8.0,androidx.credentials:credentials:1.3.0,androidx.credentials:credentials-play-services-auth:1.3.0,com.google.android.libraries.identity.googleid:googleid:1.1.1
android.enable_androidx = True
android.release_artifact = apk
android.debug_artifact = apk
# Pinned, so a build does not change when python-for-android does.
p4a.branch = v2026.05.09

[buildozer]
# Overridden in the build image (BUILDOZER_BUILD_DIR, BUILDOZER_BIN_DIR), so the build stays out of the source.
build_dir = ./.buildozer
bin_dir = ./bin
log_level = 2
warn_on_root = 0
