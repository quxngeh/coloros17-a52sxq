#!/bin/bash
# Build and sign the A52s DAX bridge APK.
# Usage: build.sh <output.apk> [versionCode] [versionName]
set -euo pipefail

out=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
vcode="${2:-13}"
vname="${3:-0.7.1}"
here=$(cd "$(dirname "$0")" && pwd)
bt="$HOME/Library/Android/sdk/build-tools/37.0.0"
android_jar="$HOME/Library/Android/sdk/platforms/android-37.0/android.jar"
key="$HOME/.android/a52sxq-dax-debug.jks"

for tool in aidl d8 aapt2 zipalign apksigner; do
  [ -x "$bt/$tool" ] || { echo "missing $bt/$tool" >&2; exit 1; }
done
[ -f "$android_jar" ] || { echo "missing $android_jar" >&2; exit 1; }

if [ ! -f "$key" ]; then
  [ -d "$HOME/.android" ] || { echo "missing ~/.android" >&2; exit 1; }
  keytool -genkeypair -keystore "$key" -storetype JKS -storepass android -keypass android \
    -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
  chmod 600 "$key"
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

"$bt/aidl" -I"$here" -o"$tmp/gen" "$here/com/oplus/audio/effectcenter/IEffectServiceCallback.aidl"
"$bt/aidl" -I"$here" -o"$tmp/gen" "$here/com/oplus/audio/effectcenter/IOplusEffectService.aidl"

mkdir -p "$tmp/classes" "$tmp/dex"
javac --release 11 -cp "$android_jar" -d "$tmp/classes" \
  "$tmp/gen/com/oplus/audio/effectcenter/IEffectServiceCallback.java" \
  "$tmp/gen/com/oplus/audio/effectcenter/IOplusEffectService.java" \
  "$here/io/github/quxng/a52dax/DaxService.java"

"$bt/d8" --min-api 34 --lib "$android_jar" --output "$tmp/dex" $(find "$tmp/classes" -name '*.class')

"$bt/aapt2" compile --dir "$here/res" -o "$tmp/res.zip"
"$bt/aapt2" link -o "$tmp/base.apk" -I "$android_jar" --manifest "$here/AndroidManifest.xml" --version-code "$vcode" --version-name "$vname" --replace-version "$tmp/res.zip"

cp "$tmp/base.apk" "$tmp/unsigned.apk"
cd "$tmp/dex" && zip -q "$tmp/unsigned.apk" classes.dex && cd "$here"
"$bt/zipalign" -f 4 "$tmp/unsigned.apk" "$tmp/aligned.apk"
"$bt/apksigner" sign --ks "$key" --ks-pass pass:android --key-pass pass:android --out "$out" "$tmp/aligned.apk"
echo "signed: $out"
