#!/usr/bin/env bash
# Build the small pywing fast-bundle launcher for Unix (Linux / macOS).
# Usage: scripts/build_launcher.sh [output_path]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/native/launcher/main.cpp"

OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
MACHINE="$(uname -m)"
case "$MACHINE" in
  x86_64|amd64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) ARCH="$MACHINE" ;;
esac

if [[ "$OS" == "darwin" ]]; then
  OUT_DIR="$ROOT/src/pywing/platforms/mac/bin"
elif [[ "$OS" == "linux" ]]; then
  OUT_DIR="$ROOT/src/pywing/platforms/linux/bin"
else
  echo "unsupported OS: $OS" >&2
  exit 1
fi

OUT="${1:-$OUT_DIR/pywing-launcher-$ARCH}"
mkdir -p "$(dirname "$OUT")"

# Prefer clang++ on macOS; on Linux prefer g++ (clang without libstdc++ headers
# is common on minimal images).
if [[ "$OS" == "darwin" ]]; then
  COMPILER="$(command -v clang++ || command -v g++ || command -v c++ || true)"
else
  COMPILER="$(command -v g++ || command -v clang++ || command -v c++ || true)"
fi
if [[ -z "$COMPILER" ]]; then
  echo "no C++ compiler found (need clang++ or g++)" >&2
  exit 1
fi

ARGS=(-std=c++17 -O2 -Wall -Wextra -o "$OUT" "$SRC")
if [[ "$OS" == "darwin" ]]; then
  ARGS=(-std=c++17 -mmacosx-version-min=11.0 -O2 -Wall -Wextra -o "$OUT" "$SRC")
fi

"$COMPILER" "${ARGS[@]}"
chmod +x "$OUT"
echo "built $OUT"
