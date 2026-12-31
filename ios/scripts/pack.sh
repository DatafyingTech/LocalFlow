#!/bin/bash
# Packs LocalFlow.app for a real iPhone into an IPA and checks it: scripts/pack.sh <LocalFlow.app> <out.ipa>
#
# The signature is ad hoc, so nobody's. AltStore, SideStore and Sideloadly replace it with the user's own, but they
# read from it that the app, the keyboard and the widget share an App Group. Without it the parts cannot talk.
set -euo pipefail
APP=$1 OUT=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
fail() { echo "::error::$*"; exit 1; }
plist() { /usr/libexec/PlistBuddy -c "Print :$2" "$1/Info.plist"; }

mkdir "$WORK/Payload"
cp -R "$APP" "$WORK/Payload/"
APP=$WORK/Payload/$(basename "$APP")

GROUP=$(plist "$APP" LocalFlowGroup)
cat > "$WORK/entitlements.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>com.apple.security.application-groups</key><array><string>$GROUP</string></array></dict></plist>
PLIST

# The files come from GitHub's computer; nothing in them may tell more than that.
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
xattr -cr "$APP"

while IFS= read -r framework; do
  binary=$framework/$(plist "$framework" CFBundleExecutable)
  [ "$(lipo -archs "$binary")" = arm64 ] || fail "$framework: $(lipo -archs "$binary")"
  vtool -show-build "$binary" | grep -qE 'platform (IOS|2)$' || fail "$framework is not for an iPhone"
  plist "$framework" CFBundleIdentifier > /dev/null && plist "$framework" MinimumOSVersion > /dev/null || fail "$framework: Info.plist"
  codesign --force --sign - --timestamp=none "$framework"
done < <(find "$APP" -name '*.framework' -type d -depth)
loose=$(find "$APP" \( -name '*.so' -o -name '*.dylib' \) | head)
[ -z "$loose" ] || fail "libraries outside a framework: $loose"

for part in LocalFlowKeyboard LocalFlowWidget; do
  [ -d "$APP/PlugIns/$part.appex" ] || fail "$part is missing"
  [ "$(plist "$APP/PlugIns/$part.appex" LocalFlowGroup)" = "$GROUP" ] || fail "$part: another App Group"
  codesign --force --sign - --timestamp=none --entitlements "$WORK/entitlements.plist" "$APP/PlugIns/$part.appex"
done
codesign --force --sign - --timestamp=none --entitlements "$WORK/entitlements.plist" "$APP"
codesign --verify --deep --strict "$APP"
for bundle in "$APP" "$APP"/PlugIns/*.appex; do
  codesign -d --entitlements - --xml "$bundle" 2> /dev/null | plutil -convert json -o - - | tee "$WORK/has"; echo " $(basename "$bundle")"
  [ "$(cat "$WORK/has")" = "{\"com.apple.security.application-groups\":[\"$GROUP\"]}" ] || fail "$bundle: other entitlements than the App Group"
done

rm -f "$OUT"
(cd "$WORK" && zip -qry "$OUT" Payload)
echo "$(basename "$OUT"): $(($(stat -f %z "$OUT") / 1000000)) MB, unpacked $(du -sm "$APP" | cut -f1) MB, $(find "$APP" -name '*.framework' -type d | wc -l | tr -d ' ') frameworks"
