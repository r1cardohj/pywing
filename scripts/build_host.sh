#!/usr/bin/env bash
# Build the macOS pywing C++ host (embeds CPython, AppKit + WKWebView + Metal).
# Output: native/build/host/pywing_host
# Usage: scripts/build_host.sh [output_binary_path]
# Optional env: ARCHS (default: host arch)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD_DIR="$ROOT/native/build/host"
OUT="$BUILD_DIR/pywing_host"
DEST="${1:-}"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "this script builds the macOS host; on Windows use scripts/build_host.bat" >&2
  exit 1
fi

mkdir -p "$BUILD_DIR"
python3 "$ROOT/scripts/write_build_stamp.py" >/dev/null

ARCHS="${ARCHS:-$(uname -m)}"
BUILT=()
for ARCH in $ARCHS; do
  BIN_OUT="$BUILD_DIR/pywing_host-$ARCH"
  clang++ \
    -std=c++17 -arch "$ARCH" -mmacosx-version-min=11.0 -O2 -Wall -Wextra \
    -fobjc-arc \
    -I"$ROOT/native/build" -I"$ROOT/native/include" -I"$ROOT/native/ui" -I"$ROOT/native/host" \
    "$ROOT/native/host/host_mac.mm" \
    "$ROOT/native/host/main_mac.cpp" \
    "$ROOT/native/pywing_ui.cpp" \
    "$ROOT/native/ui/ui_engine.cpp" \
    "$ROOT/native/ui/metal_renderer.mm" \
    -o "$BIN_OUT" \
    -framework AppKit \
    -framework Foundation \
    -framework WebKit \
    -framework CoreText \
    -framework CoreGraphics \
    -framework Metal \
    -framework QuartzCore \
    -framework Carbon
  BUILT+=("$BIN_OUT")
done

if [[ "${#BUILT[@]}" -gt 1 ]]; then
  lipo -create "${BUILT[@]}" -output "$OUT"
  rm -f "${BUILT[@]}"
else
  mv -f "${BUILT[0]}" "$OUT"
fi
codesign --force --sign - "$OUT"
echo "built $OUT"

if [[ -n "$DEST" ]]; then
  if [[ -d "$DEST" ]]; then
    DEST="$DEST/pywing_host"
  fi
  mkdir -p "$(dirname "$DEST")"
  cp "$OUT" "$DEST"
  codesign --force --sign - "$DEST"
  echo "copied to $DEST"
fi
