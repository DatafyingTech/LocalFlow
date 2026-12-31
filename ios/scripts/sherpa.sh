#!/bin/bash
# Builds the speech library for the iPhone and its simulator into ios/Frameworks (not in Git): sherpa-onnx
# (Apache-2.0) with ONNX Runtime (MIT), the same commit as on Android. Takes minutes, once.
set -euo pipefail
cd "$(dirname "$0")/.."

COMMIT=372085d359e260744843084ba9f5849a62ff96cb   # the first release after 2.0.4 will do too
ORT=1.32.0
ORT_SHA=2fd99488c8033955795fd5b8785cd7308486fdbff7ec304685e8fe2b83137172
OUT=Frameworks/SherpaOnnx.xcframework
MARK="$OUT/built-from.txt"
WANT="$COMMIT $ORT $(shasum -a 256 scripts/sherpa.sh | cut -c1-16)"
[ "$(cat "$MARK" 2>/dev/null)" = "$WANT" ] && { echo "$OUT is there"; exit 0; }

WORK=$PWD/build/sherpa
rm -rf "$WORK" "$OUT"
mkdir -p "$WORK" Frameworks
cd "$WORK"
curl -fsSL --retry 5 -o ort.zip "https://github.com/csukuangfj/onnxruntime-libs/releases/download/v$ORT/onnxruntime-ios-static-xcframework-$ORT.xcframework.zip"
echo "$ORT_SHA  ort.zip" | shasum -a 256 -c -
unzip -q ort.zip
git init -q src
git -C src fetch -q --depth 1 https://github.com/k2-fsa/sherpa-onnx "$COMMIT"
git -C src checkout -q FETCH_HEAD

# Two calls that its C interface lacks: how sure the voice detector is (Kotlin has it), and a decoding that says
# when it failed instead of ending the app.
cat > localflow.h <<'H'
#pragma once
#include "c-api.h"
#ifdef __cplusplus
extern "C" {
#endif
/// From 0 to 1; below 0 when it failed.
float LocalFlowVoice(const SherpaOnnxVoiceActivityDetector *p, const float *samples, int32_t n);
/// 1 when it worked.
int32_t LocalFlowDecode(const SherpaOnnxOfflineRecognizer *recognizer, const SherpaOnnxOfflineStream *stream);
#ifdef __cplusplus
}
#endif
H
cat >> src/sherpa-onnx/c-api/c-api.cc <<'C'

extern "C" float LocalFlowVoice(const SherpaOnnxVoiceActivityDetector *p, const float *samples, int32_t n) {
  try {
    return p->impl->Compute(samples, n);
  } catch (...) {
    return -1;
  }
}

extern "C" int32_t LocalFlowDecode(const SherpaOnnxOfflineRecognizer *recognizer, const SherpaOnnxOfflineStream *stream) {
  try {
    recognizer->impl->DecodeStream(stream->impl.get());
    return 1;
  } catch (...) {
    return 0;
  }
}
C

build() { # platform for CMake, slice of ONNX Runtime
  export SHERPA_ONNXRUNTIME_LIB_DIR="$WORK/onnxruntime.xcframework/$2"
  export SHERPA_ONNXRUNTIME_INCLUDE_DIR="$SHERPA_ONNXRUNTIME_LIB_DIR/onnxruntime.framework/Headers"
  # The options of its own build-ios-no-tts.sh.
  cmake -S src -B "$1" -DCMAKE_TOOLCHAIN_FILE="$WORK/src/toolchains/ios.toolchain.cmake" -DPLATFORM="$1" -DDEPLOYMENT_TARGET=17.0 \
    -DENABLE_BITCODE=0 -DENABLE_ARC=1 -DENABLE_VISIBILITY=0 -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
    -DSHERPA_ONNX_ENABLE_PYTHON=OFF -DSHERPA_ONNX_ENABLE_BINARY=OFF -DSHERPA_ONNX_ENABLE_TESTS=OFF -DSHERPA_ONNX_ENABLE_CHECK=OFF \
    -DSHERPA_ONNX_ENABLE_PORTAUDIO=OFF -DSHERPA_ONNX_ENABLE_JNI=OFF -DSHERPA_ONNX_ENABLE_C_API=ON -DSHERPA_ONNX_ENABLE_WEBSOCKET=OFF \
    -DSHERPA_ONNX_ENABLE_TTS=OFF > "$1.log" || { tail -50 "$1.log"; exit 1; }
  cmake --build "$1" -j "$(sysctl -n hw.ncpu)" >> "$1.log" 2>&1 || { grep -E "error|Error" "$1.log" | head -30; tail -30 "$1.log"; exit 1; }
  # One file with everything in it.
  libtool -static -no_warning_for_no_symbols -o "$1/libSherpaOnnx.a" $(find "$1/lib" -name "*.a") "$SHERPA_ONNXRUNTIME_LIB_DIR/onnxruntime.framework/onnxruntime"
  ls -la "$1/libSherpaOnnx.a"
}
ls onnxruntime.xcframework
build SIMULATORARM64 ios-arm64_x86_64-simulator
build OS64 ios-arm64

mkdir headers
cp src/sherpa-onnx/c-api/c-api.h localflow.h headers/
cat > headers/module.modulemap <<'M'
module SherpaOnnx {
  header "c-api.h"
  header "localflow.h"
  export *
}
M
cd ../..
xcodebuild -create-xcframework -library "$WORK/SIMULATORARM64/libSherpaOnnx.a" -headers "$WORK/headers" \
  -library "$WORK/OS64/libSherpaOnnx.a" -headers "$WORK/headers" -output "$OUT"
echo "$WANT" > "$MARK"
rm -rf "$WORK"
