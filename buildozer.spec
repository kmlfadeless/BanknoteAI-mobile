[app]
title = BanknoteAI
package.name = banknoteai
package.domain = dev.lozhkin
source.dir = .
source.include_exts = py,png,xml
source.include_patterns = assets/*.png
source.exclude_dirs = tests,bin,.buildozer,.github,.venv
version.regex = __version__ = ["'](.*)["']
version.filename = %(source.dir)s/banknoteai/__init__.py
# Pinned: python-for-android builds each of these from its own recipe (pillow: shrinking photos before upload).
requirements = python3,kivy==2.3.1,requests,urllib3,certifi,charset-normalizer,idna,pillow,pyjnius,android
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
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = False
# The sign-in link from the browser (banknoteai://signed-in) comes back to the running app.
android.manifest.intent_filters = intent_filters.xml
android.manifest.launch_mode = singleTask
android.release_artifact = apk
android.debug_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 0
