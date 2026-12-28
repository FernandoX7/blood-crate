#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
SYSROOT="${BLOOD_MUSL_SYSROOT:-$CACHE_ROOT/sysroot/aarch64-linux-musl}"
KERNEL_MODS="$CACHE_ROOT/kernel/modules"
OUT_DIR="${1:-$CACHE_ROOT/guest}"

"$ROOT/scripts/vm/setup-musl-sysroot.sh"
"$ROOT/scripts/vm/fetch-kernel.sh"

mkdir -p "$OUT_DIR"
GUEST_BIN="$OUT_DIR/guest_init"
INITRD="$OUT_DIR/initramfs.cpio.gz"

echo "[guest-initramfs] cross-compiling app/guest_init -> aarch64-unknown-linux-musl"
cd "$ROOT"
BLOOD_MUSL_SYSROOT="$SYSROOT" blood build --release --opt z \
  bloodcrate_guest_init.main \
  --target aarch64-unknown-linux-musl \
  -o "$GUEST_BIN"

if ! file "$GUEST_BIN" | grep -q "ARM aarch64.*statically linked"; then
  echo "[guest-initramfs] expected static aarch64 ELF binary, got: $(file "$GUEST_BIN")" >&2
  exit 1
fi
BIN_BYTES="$(wc -c < "$GUEST_BIN" | tr -d ' ')"
echo "[guest-initramfs] static guest_init size: ${BIN_BYTES} bytes"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/proc" "$STAGE/sys" "$STAGE/dev" "$STAGE/tmp" "$STAGE/run" "$STAGE/mnt/host" "$STAGE/mnt/root" "$STAGE/lib/modules"
cp "$GUEST_BIN" "$STAGE/init"
chmod 0755 "$STAGE/init"
cp "$KERNEL_MODS"/*.ko "$STAGE/lib/modules/"

(
  cd "$STAGE"
  find . | LC_ALL=C sort | cpio -o -H newc --quiet | gzip -9 > "$INITRD"
)

INITRD_BYTES="$(wc -c < "$INITRD" | tr -d ' ')"
echo "[guest-initramfs] packed $INITRD (${INITRD_BYTES} bytes)"
