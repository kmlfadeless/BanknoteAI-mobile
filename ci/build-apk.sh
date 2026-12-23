#!/bin/sh
# Inside the build image: builds the release APK and signs it with the upload key.
# In: the app at /app (read-only), the keystore at /keystore/upload.jks (read-only), KEYSTORE_PASSWORD, KEY_ALIAS,
# KEY_PASSWORD in the environment. Out: /app/dist/banknoteai-<version>.apk and its .sha256.
set -eu
keystore=/keystore/upload.jks
[ -f "$keystore" ] || { echo "No keystore at $keystore" >&2; exit 1; }
for name in KEYSTORE_PASSWORD KEY_ALIAS KEY_PASSWORD; do
    eval "value=\${$name:-}"
    [ -n "$value" ] || { echo "$name is not set" >&2; exit 1; }
done
version=$(sed -n 's/^__version__ = ["'"'"']\(.*\)["'"'"']$/\1/p' /app/banknoteai/__init__.py)
[ -n "$version" ] || { echo "No __version__ in banknoteai/__init__.py" >&2; exit 1; }

mkdir -p "$HOME" "$BUILDOZER_BUILD_DIR" "$BUILDOZER_BIN_DIR"
rm -f "$BUILDOZER_BIN_DIR"/*.apk

# Buildozer 1.6 installs the newest build-tools, which can be a preview that does not install, and then stops
# ("Aidl not found"). So the SDK (as Buildozer would download it) and a fixed build-tools come first.
sdk=$HOME/.buildozer/android/platform/android-sdk
build_tools=35.0.0
if [ ! -x "$sdk/tools/bin/sdkmanager" ]; then
    mkdir -p "$sdk"
    curl -fsSL -o "$sdk/tools.zip" https://dl.google.com/android/repository/commandlinetools-linux-6514223_latest.zip
    unzip -q -o "$sdk/tools.zip" -d "$sdk"
    rm -f "$sdk/tools.zip"
fi
if [ ! -x "$sdk/build-tools/$build_tools/aidl" ]; then
    yes | "$sdk/tools/bin/sdkmanager" --sdk_root="$sdk" --licenses > /dev/null || true
    "$sdk/tools/bin/sdkmanager" --sdk_root="$sdk" "build-tools;$build_tools" > /dev/null
fi

# python-for-android installs the pure-Python packages with a pip venv it makes in the cached build folder, and
# reuses it: a half-upgraded pip there breaks the next build ("cannot import name 'capture_logging'"). Made anew.
rm -rf "${BUILDOZER_BUILD_DIR:?}"/android/platform/build-*/build/venv

# python-for-android keeps a package it finds installed, whatever its version, and a finished distribution with it. So
# when the packages in buildozer.spec have changed since the last build in this cache, both are made anew. It also keeps
# the unpacked source and the libraries of a recipe: when the recipes have changed (its release, recipes/ here, or the
# version of Kivy or pyjnius), everything is compiled anew. Only these: the SDK, the NDK and the downloads stay.
packages=$(grep -E '^requirements *=' buildozer.spec)
recipes=$(grep -E '^p4a\.' buildozer.spec; grep -oE '(kivy|pyjnius)==[0-9.]+' buildozer.spec; find recipes -name '*.py' -exec sha256sum {} + | sort)
built=$BUILDOZER_BUILD_DIR/packages.txt
built_recipes=$BUILDOZER_BUILD_DIR/recipes.txt
if [ "$(cat "$built_recipes" 2>/dev/null)" != "$recipes" ]; then
    echo "The recipes have changed since the last build here: compiling everything anew"
    rm -rf "${BUILDOZER_BUILD_DIR:?}"/android/platform/build-*/build "${BUILDOZER_BUILD_DIR:?}"/android/platform/build-*/dists
    rm -f "$built" "$built_recipes"
elif [ "$(cat "$built" 2>/dev/null)" != "$packages" ]; then
    echo "The packages have changed since the last build here: installing them anew"
    rm -rf "${BUILDOZER_BUILD_DIR:?}"/android/platform/build-*/build/python-installs \
        "${BUILDOZER_BUILD_DIR:?}"/android/platform/build-*/dists
    rm -f "$built"
fi

# The passwords are for apksigner only: python-for-android and Gradle never see them.
env -u KEYSTORE_PASSWORD -u KEY_PASSWORD buildozer android release

unsigned=$(ls "$BUILDOZER_BIN_DIR"/*-release-unsigned.apk)
tools=$sdk/build-tools/$build_tools
work=$(mktemp -d)

# What was really packaged: Pillow and the libjpeg-turbo inside it must be those of recipes/, not something older from
# the cache or from python-for-android's own recipes.
unzip -q "$unsigned" 'lib/*/libpybundle.so' -d "$work/apk"
mkdir "$work/bundle"
tar -xf "$work"/apk/lib/*/libpybundle.so -C "$work/bundle"
packaged=$work/bundle/_python_bundle/site-packages
for library in Pillow jpeg; do
    wanted=$(sed -n 's/^ *version = "\(.*\)"$/\1/p' "recipes/$library/__init__.py")
    case $library in
        Pillow) found=$(sed -n 's/^Version: //p' "$packaged"/pillow-*.dist-info/METADATA)
                grep -aqF "$wanted" "$packaged/PIL/_imaging.so" || found="$found, but not its compiled part" ;;
        jpeg) found=$(grep -aoE 'libjpeg-turbo version [0-9.]+' "$packaged/PIL/_imaging.so" | sed 's/.* //' | sort -u) ;;
    esac
    [ -n "$wanted" ] && [ "$found" = "$wanted" ] \
        || { echo "The APK has $library '$found' instead of '$wanted'" >&2; exit 1; }
    echo "In the APK: $library $found"
done
for requirement in $(sed -n 's/^requirements *= *//p' buildozer.spec | tr ',' ' '); do
    case $requirement in *==*) ;; *) continue ;; esac
    name=$(printf '%s' "${requirement%%==*}" | tr '-' '_')
    found=$(find "$packaged" -maxdepth 1 -iname "$name-*.dist-info" -exec sed -n 's/^Version: //p' {}/METADATA \;)
    [ "$found" = "${requirement#*==}" ] || { echo "The APK has $name '$found' instead of '$requirement'" >&2; exit 1; }
done
echo "In the APK: every package of buildozer.spec in its version"
# A library can add permissions of its own. Only these are allowed (docs/development.md, "Dependency updates"): the one
# of buildozer.spec, and those of androidx.credentials (through androidx.biometric) and androidx.core.
wanted=$(sort <<PERMISSIONS
android.permission.INTERNET
android.permission.USE_BIOMETRIC
android.permission.USE_FINGERPRINT
dev.lozhkin.banknoteai.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION
PERMISSIONS
)
found=$("$tools/aapt" dump permissions "$unsigned" | sed -n "s/^uses-permission[^:]*: name='\([^']*\)'.*/\1/p" | sort)
[ "$found" = "$wanted" ] || { echo "The APK has the permissions '$found' instead of '$wanted'" >&2; exit 1; }
echo "In the APK: only the allowed permissions"
printf '%s\n' "$packages" > "$built"
printf '%s\n' "$recipes" > "$built_recipes"

"$tools/zipalign" -f -p 4 "$unsigned" "$work/aligned.apk"
"$tools/apksigner" sign --ks "$keystore" --ks-key-alias "$KEY_ALIAS" \
    --ks-pass env:KEYSTORE_PASSWORD --key-pass env:KEY_PASSWORD \
    --out "$work/signed.apk" "$work/aligned.apk"
"$tools/apksigner" verify "$work/signed.apk"

mkdir -p /app/dist
out="banknoteai-$version.apk"
cp "$work/signed.apk" "/app/dist/$out"
(cd /app/dist && sha256sum "$out" > "$out.sha256")
rm -rf "$work"
echo "Built dist/$out"
