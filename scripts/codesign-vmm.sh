#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${1:-$ROOT/dist/bloodcrate-vmm}"
ENTITLEMENTS="${2:-$ROOT/entitlements/vmm.entitlements}"

if [ ! -f "$BIN" ]; then
  echo "codesign-vmm: binary not found: $BIN" >&2
  exit 1
fi
if [ ! -f "$ENTITLEMENTS" ]; then
  echo "codesign-vmm: entitlements not found: $ENTITLEMENTS" >&2
  exit 1
fi

codesign --force --sign - --entitlements "$ENTITLEMENTS" "$BIN"
codesign --verify --strict "$BIN"
if ! codesign -d --entitlements - --xml "$BIN" 2>/dev/null | grep -q "com.apple.security.virtualization"; then
  echo "codesign-vmm: missing com.apple.security.virtualization entitlement on $BIN" >&2
  exit 1
fi
echo "[codesign-vmm] signed and verified: $BIN"
