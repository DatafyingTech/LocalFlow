#!/bin/bash
# A build step of the app (see project.yml): puts Python, numpy and the shared text rules into it, straight from
# localflow/ and android/, and makes a framework of every compiled module, as iOS demands
# (https://docs.python.org/3/using/ios.html).
set -euo pipefail
FROM=$SRCROOT/Frameworks/python
REPO=$SRCROOT/..
APP=$TARGET_BUILD_DIR/$UNLOCALIZED_RESOURCES_FOLDER_PATH
LIB=python/lib/python3.14
[ -d "$FROM/$PLATFORM_NAME" ] || { echo "error: run ios/scripts/python.sh first"; exit 1; }

rm -rf "$APP/python"
mkdir -p "$APP/$LIB" "$APP/python/app/localflow"
cp -R "$FROM/lib/" "$APP/$LIB/"
cp -R "$FROM/$PLATFORM_NAME/lib-dynload" "$APP/$LIB/"
cp -R "$FROM/$PLATFORM_NAME/packages" "$APP/python/"

# The same files as on Android: the list is in its build file.
SHARED=$(sed -n '/^val sharedFiles/,/^)/p' "$REPO/android/app/build.gradle.kts" | grep -oE '"[a-z_]+"' | tr -d '"')
[ "$(echo "$SHARED" | wc -l)" -ge 10 ] || { echo "error: no list of shared files in android/app/build.gradle.kts"; exit 1; }
for f in $SHARED; do cp "$REPO/localflow/$f.py" "$APP/python/app/localflow/"; done
cp "$REPO/android/app/src/main/python/phone.py" "$SRCROOT/Engine/iphone.py" "$APP/python/app/"
cp "$REPO/android/app/src/main/assets/"{cleanup.json,silero_vad.int8.onnx} "$APP/python/"
"$FROM/python3.14" -m compileall -q -b "$APP/python/app"
find "$APP/python/app" -name "*.py" -delete
find "$APP/python/app" -name __pycache__ -type d -prune -exec rm -rf {} +

find "$APP/python" -name "*.so" | while read -r so; do
  short=${so#"$APP/"}
  name=${short#"$LIB/lib-dynload/"}; name=${name#python/packages/}
  name=$(echo "${name%%.*}" | tr / .)                       # numpy._core._multiarray_umath
  framework=Frameworks/$name.framework
  rm -rf "${APP:?}/$framework"
  mkdir -p "$APP/$framework"
  mv "$so" "$APP/$framework/$name"
  echo "$framework/$name" > "${so%.so}.fwork"               # how Python finds it, and back
  echo "${short%.so}.fwork" > "$APP/$framework/$name.origin"
  least=$(xcrun vtool -show-build "$APP/$framework/$name" | awk '$1 == "minos" { print $2; exit }')
  plist=$APP/$framework/Info.plist
  plutil -create xml1 "$plist"
  for pair in CFBundleExecutable="$name" CFBundleIdentifier="$PRODUCT_BUNDLE_IDENTIFIER.python.$(echo "$name" | tr _ -)" CFBundleName="$name" \
    CFBundlePackageType=FMWK CFBundleInfoDictionaryVersion=6.0 CFBundleShortVersionString=1.0 CFBundleVersion=1 MinimumOSVersion="$least"; do
    plutil -insert "${pair%%=*}" -string "${pair#*=}" "$plist"
  done
  plutil -insert CFBundleSupportedPlatforms -json "[\"$([ "$PLATFORM_NAME" = iphoneos ] && echo iPhoneOS || echo iPhoneSimulator)\"]" "$plist"
  if [ "${CODE_SIGNING_ALLOWED:-YES}" = YES ] && [ -n "${EXPANDED_CODE_SIGN_IDENTITY:-}" ]; then
    codesign --force --sign "$EXPANDED_CODE_SIGN_IDENTITY" --timestamp=none --generate-entitlement-der "$APP/$framework"
  fi
done
echo "Python: $(du -sh "$APP/python" | cut -f1), $(ls -d "$APP"/Frameworks/*.framework | wc -l | tr -d ' ') frameworks"
