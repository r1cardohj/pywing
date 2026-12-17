#!/usr/bin/env bash
# Copy CI-built launcher artifacts into the package tree for wheel builds.
#
# Expected layout (from actions/download-artifact with merge-multiple, or a
# directory per artifact name):
#   <dir>/pywing-launcher-linux-x86_64/pywing-launcher-x86_64
#   <dir>/pywing-launcher-darwin-arm64/pywing-launcher-arm64
#   <dir>/pywing-launcher-windows-x86_64/pywing-launcher.exe
# Or flat files anywhere under <dir> matching those basenames.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:?usage: stage_launcher_artifacts.sh <artifacts-dir>}"

find_artifact() {
  local name="$1"
  local candidate
  candidate="$(find "$SRC" -type f -name "$name" | head -n 1 || true)"
  if [[ -z "$candidate" ]]; then
    return 1
  fi
  printf '%s' "$candidate"
}

stage_required() {
  local relative="$1"
  local name
  name="$(basename "$relative")"
  local dest="$ROOT/src/pywing/platforms/$relative"
  local found
  if found="$(find_artifact "$name")"; then
    mkdir -p "$(dirname "$dest")"
    cp -f "$found" "$dest"
    if [[ "$name" != *.exe ]]; then
      chmod +x "$dest"
    fi
    echo "staged $found -> $dest"
    return 0
  fi
  # CI rebuild may miss a platform (e.g. macos-latest capacity). Prefer the
  # VCS-tracked launcher already in the checkout over failing the release.
  if [[ -f "$dest" ]]; then
    if [[ "$name" != *.exe ]]; then
      chmod +x "$dest"
    fi
    echo "keeping VCS launcher (no CI artifact): $dest"
    return 0
  fi
  echo "missing required launcher artifact: $name" >&2
  return 1
}

stage_optional() {
  local relative="$1"
  local name
  name="$(basename "$relative")"
  local found
  if ! found="$(find_artifact "$name")"; then
    echo "optional launcher not present: $name"
    return 0
  fi
  local dest="$ROOT/src/pywing/platforms/$relative"
  mkdir -p "$(dirname "$dest")"
  cp -f "$found" "$dest"
  chmod +x "$dest"
  echo "staged $found -> $dest"
}

stage_required "linux/bin/pywing-launcher-x86_64"
stage_required "mac/bin/pywing-launcher-arm64"
stage_required "win/bin/pywing-launcher.exe"
stage_optional "linux/bin/pywing-launcher-arm64"
stage_optional "mac/bin/pywing-launcher-x86_64"
