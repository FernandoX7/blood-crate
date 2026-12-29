#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
abs_path() {
  case "$1" in
    /*) printf '%s\n' "$1" ;;
    *) printf '%s/%s\n' "$(pwd)" "$1" ;;
  esac
}
CACHE_ROOT="$(abs_path "${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}")"
export BLOODCRATE_CACHE_DIR="$CACHE_ROOT"
SYSROOT="$(abs_path "${BLOOD_MUSL_SYSROOT:-$CACHE_ROOT/sysroot/aarch64-linux-musl}")"
OUT_DIR="$(abs_path "${1:-$CACHE_ROOT/guest}")"

"$ROOT/scripts/vm/setup-musl-sysroot.sh"

mkdir -p "$OUT_DIR"
GUEST_BIN="$OUT_DIR/guest_init"
INITRD="$OUT_DIR/initramfs.cpio.gz"

echo "[guest-initramfs] cross-compiling app/guest_init -> aarch64-unknown-linux-musl"
(
  cd "$ROOT"
  BLOOD_MUSL_SYSROOT="$SYSROOT" blood build --release --opt z --lto thin \
    bloodcrate_guest_init.main \
    --target aarch64-unknown-linux-musl \
    -o "$GUEST_BIN"
)

if ! file "$GUEST_BIN" | grep -q "ARM aarch64.*statically linked"; then
  echo "[guest-initramfs] expected static aarch64 ELF binary, got: $(file "$GUEST_BIN")" >&2
  exit 1
fi
BIN_BYTES="$(wc -c < "$GUEST_BIN" | tr -d ' ')"
echo "[guest-initramfs] static guest_init size: ${BIN_BYTES} bytes"

BLOODCRATE_GUEST_INIT="$GUEST_BIN" "$ROOT/scripts/vm/pack-initramfs.sh" "$INITRD"
