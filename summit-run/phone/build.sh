#!/bin/sh
# Builds release/EmberPass-<version>.apk. On Ubuntu: apt install aapt apksigner zipalign dalvik-exchange libandroid-23-java, plus a JDK.
# KEYSTORE must point at the app's signing key (alias "ember", password "emberpass"). The file is the secret: keep it private and keep it, because updates need the same key.
set -eu
cd "$(dirname "$0")"; : "${KEYSTORE:?set KEYSTORE to the signing key}"
SDK=${ANDROID_JAR:-/usr/share/java/com.android.android-23.jar}; V=$(sed -n 's/.*versionName="\([^"]*\)".*/\1/p' AndroidManifest.xml); OUT=release/EmberPass-$V.apk
rm -rf build; mkdir -p build/assets/game build/stubs build/classes release
for f in index.html style.css src assets vendor; do cp -r "../$f" build/assets/game/; done
javac -nowarn --release 8 -cp "$SDK" -d build/stubs stubs/android/webkit/*.java
javac -nowarn --release 8 -cp "$SDK:build/stubs" -d build/classes src/com/emberpass/game/*.java
dalvik-exchange --dex --min-sdk-version=26 --output=build/classes.dex build/classes
aapt package -f -M AndroidManifest.xml -S res -A build/assets -I "$SDK" -F build/raw.apk
(cd build && aapt add raw.apk classes.dex >/dev/null)
zipalign -f -p 4 build/raw.apk build/aligned.apk
apksigner sign --v2-signing-enabled true --ks "$KEYSTORE" --ks-key-alias ember --ks-pass pass:emberpass --out "$OUT" build/aligned.apk
apksigner verify --min-sdk-version 29 "$OUT"; rm -f "$OUT.idsig"; ls -l "$OUT"
