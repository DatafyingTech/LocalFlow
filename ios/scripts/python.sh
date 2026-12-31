#!/bin/bash
# Fetches Python 3.14 (PSF, packed by BeeWare) and numpy (BSD) for the iPhone and its simulator into ios/Frameworks
# (not in Git), without what the app never uses. Needs Python 3.14 on the Mac, to compile the files beforehand.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=3.14-b16
PYTHON_SHA=6325ff19b7ec06d0d90b882903d24000ff6935f1e8936674a100c6115cca26f2
NUMPY=2.6.0
WHEELS=https://files.pythonhosted.org/packages
PHONE_WHEEL=36/a2/487867ea85f83b75d95af13a8881b657ff75fdfbc44a08abd406a68e49ba/numpy-$NUMPY-cp314-cp314-ios_17_0_arm64_iphoneos.whl
PHONE_SHA=e4ad42ca7d036fe89b4b55feb1125b155c5a8ad67a9f34a12909ae76f664de67
SIMULATOR_WHEEL=c9/54/e31dc970d7b1b4f814fa5874d2218d0dfdf13d0a0203327613eacc0c84f0/numpy-$NUMPY-cp314-cp314-ios_17_0_arm64_iphonesimulator.whl
SIMULATOR_SHA=29124ad002bc632217cb3ad0051339981c730f7efe1dfec0385222179c7c2b4b
# Every compiled module becomes a framework that has to be signed, so only these.
MODULES="_bisect _heapq _json _pickle _random _struct array binascii math select unicodedata zlib"

OUT=Frameworks/python
WANT="$PYTHON $NUMPY $(shasum -a 256 scripts/python.sh | cut -c1-16)"
[ "$(cat "$OUT/built-from.txt" 2>/dev/null)" = "$WANT" ] && { echo "$OUT is there"; exit 0; }

command -v python3.14 > /dev/null || { echo "error: Python 3.14 is needed (brew install python@3.14)"; exit 1; }
WORK=build/python
rm -rf "$WORK" "$OUT" Frameworks/Python.xcframework
mkdir -p "$WORK" "$OUT"
fetch() { # address, checksum, file
  curl -fsSL --retry 5 -o "$WORK/$3" "$1"
  echo "$2  $WORK/$3" | shasum -a 256 -c -
}
fetch "https://github.com/beeware/Python-Apple-support/releases/download/$PYTHON/Python-3.14-iOS-support.${PYTHON#*-}.tar.gz" $PYTHON_SHA python.tar.gz
fetch "$WHEELS/$PHONE_WHEEL" $PHONE_SHA iphoneos.whl
fetch "$WHEELS/$SIMULATOR_WHEEL" $SIMULATOR_SHA iphonesimulator.whl
tar xzf "$WORK/python.tar.gz" -C "$WORK"
FROM=$WORK/Python.xcframework

mkdir -p Frameworks/Python.xcframework/{ios-arm64,ios-arm64_x86_64-simulator}
cp "$FROM/Info.plist" Frameworks/Python.xcframework/
for slice in ios-arm64 ios-arm64_x86_64-simulator; do cp -R "$FROM/$slice/Python.framework" "Frameworks/Python.xcframework/$slice/"; done

cp -R "$FROM/lib/python3.14" "$OUT/lib"
(cd "$OUT/lib" && rm -rf test idlelib tkinter turtledemo turtle.py ensurepip pydoc.py pydoc_data venv _pyrepl unittest asyncio multiprocessing \
  email http xml xmlrpc sqlite3 curses dbm wsgiref site-packages lib-dynload)
for platform in iphoneos iphonesimulator; do
  slice=ios-arm64; [ $platform = iphonesimulator ] && slice=ios-arm64_x86_64-simulator
  mkdir -p "$OUT/$platform/lib-dynload"
  for m in $MODULES; do cp "$FROM/$slice/lib-arm64/python3.14/lib-dynload/$m".cpython-314-*.so "$OUT/$platform/lib-dynload/"; done
  unzip -q "$WORK/$platform.whl" -d "$OUT/$platform/packages"
  (cd "$OUT/$platform/packages/numpy" && rm -rf f2py random fft polynomial testing tests _pyinstaller doc _core/include _core/lib conftest.py &&
    find . \( -name "*_tests.*.so" -o -name "_simd.*.so" -o -name "*.pyi" -o -name "*.pxd" -o -name "*.a" \) -delete &&
    find . -name tests -type d -prune -exec rm -rf {} +)
done
# The phone cannot store compiled files beside the originals, so it gets only the compiled ones: a quicker start.
python3.14 -m compileall -q -b "$OUT"
find "$OUT" -name "*.py" -delete
find "$OUT" -name __pycache__ -type d -prune -exec rm -rf {} +
ln -sfn "$(command -v python3.14)" "$OUT/python3.14"   # for embed_python.sh
echo "$WANT" > "$OUT/built-from.txt"
du -sh "$OUT"/*
rm -rf "$WORK"
