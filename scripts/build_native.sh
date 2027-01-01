#!/usr/bin/env bash
# Build the macOS native UI shim (Metal + AppKit + CoreText) into the package.
# Includes pn_host_* exports so App.run() can use the C++ host on macOS.
# Builds a universal2 (arm64 + x86_64) dylib by default; override with ARCHS.
# Usage: scripts/build_native.sh [output_path]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/src/pywing/platforms/mac/bin/pywing_native.dylib}"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "this script builds the macOS native UI shim; on Windows use scripts/build_native.bat" >&2
  exit 1
fi

BUILD_DIR="$ROOT/native/build"
mkdir -p "$(dirname "$OUT")" "$BUILD_DIR"
python3 "$ROOT/scripts/write_build_stamp.py" >/dev/null

ARCHS="${ARCHS:-arm64 x86_64}"
BUILT=()
for ARCH in $ARCHS; do
  ARCH_OUT="$BUILD_DIR/pywing_native-$ARCH.dylib"
  clang++ \
    -std=c++17 -arch "$ARCH" -mmacosx-version-min=11.0 -O2 -Wall -Wextra \
    -fobjc-arc -fPIC -shared \
    -I"$ROOT/native/build" -I"$ROOT/native/include" -I"$ROOT/native/ui" -I"$ROOT/native/host" \
    "$ROOT/native/pywing_ui.cpp" \
    "$ROOT/native/ui/ui_engine.cpp" \
    "$ROOT/native/ui/metal_renderer.mm" \
    "$ROOT/native/host/host_mac.mm" \
    -o "$ARCH_OUT" \
    -framework AppKit \
    -framework Foundation \
    -framework WebKit \
    -framework CoreText \
    -framework CoreGraphics \
    -framework Metal \
    -framework QuartzCore \
    -framework Carbon
  BUILT+=("$ARCH_OUT")
done

if [[ "${#BUILT[@]}" -gt 1 ]]; then
  lipo -create "${BUILT[@]}" -output "$OUT"
else
  cp "${BUILT[0]}" "$OUT"
fi
codesign --force --sign - "$OUT"
echo "built $OUT"
