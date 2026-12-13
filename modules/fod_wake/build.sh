#!/usr/bin/env bash
# Rebuilds smali/ from src/ (javac -> d8 -> apktool/baksmali).
# The port copies the A52sxqFodWake*.smali files into oplus-services.jar;
# commit both after a change. The stubs/ tree is compile-time classpath
# only (hidden system_server APIs) and is never installed.
#
# Needs: javac, an Android SDK (ANDROID_HOME or ~/Library/Android/sdk) with
# platforms/android-34 and build-tools >= 34, and apktool.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
android_jar="$sdk/platforms/android-34/android.jar"
d8="$(ls -d "$sdk"/build-tools/*/d8 | sort -V | tail -1)"
[ -f "$android_jar" ] || { echo "missing $android_jar" >&2; exit 1; }
[ -x "$d8" ] || { echo "missing d8 in $sdk/build-tools" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

mkdir -p "$work/classes"
javac --release 11 -Xlint:-options -cp "$android_jar" -d "$work/classes" \
    $(find "$here/src" "$here/stubs" -name '*.java')
"$d8" --min-api 34 --output "$work" \
    $(find "$work/classes" -name 'A52sxqFodWake*.class')
(cd "$work" && zip -q out.jar classes.dex)
apktool d -q -f "$work/out.jar" -o "$work/decoded" >/dev/null

mkdir -p "$here/smali"
cp "$work"/decoded/smali/com/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake*.smali \
    "$here/smali/"
ls "$here/smali" | sort
