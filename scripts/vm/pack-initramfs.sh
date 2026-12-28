#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Packs initramfs.cpio.gz from a prebuilt MIT/Apache-2.0 static ARM64 guest_init
# binary and user-cached Alpine kernel .ko modules with zero compiler toolchain.
SCRIPT_PATH="${BASH_SOURCE[0]}"
while [ -L "$SCRIPT_PATH" ]; do
  LINK_DIR="$(cd -P "$(dirname "$SCRIPT_PATH")" && pwd)"
  SCRIPT_PATH="$(readlink "$SCRIPT_PATH")"
  case "$SCRIPT_PATH" in
    /*) ;;
    *) SCRIPT_PATH="$LINK_DIR/$SCRIPT_PATH" ;;
  esac
done
SCRIPT_DIR="$(cd -P "$(dirname "$SCRIPT_PATH")" && pwd)"
ROOT="$(cd -P "$SCRIPT_DIR/../.." && pwd)"
FETCH_KERNEL_SCRIPT="$SCRIPT_DIR/fetch-kernel.sh"

IS_APP_BUNDLE=0
BUNDLED_GUEST_BIN=""
if [ "$(basename "$ROOT")" = "Resources" ] && [ "$(basename "$(dirname "$ROOT")")" = "Contents" ] && [ ! -f "$ROOT/workspace.blood" ]; then
  IS_APP_BUNDLE=1
  BUNDLED_GUEST_BIN="$ROOT/guest/guest_init"
fi

abs_path() {
  case "$1" in
    /*) printf '%s\n' "$1" ;;
    *) printf '%s/%s\n' "$(pwd)" "$1" ;;
  esac
}

CACHE_ROOT="$(abs_path "${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}")"
export BLOODCRATE_CACHE_DIR="$CACHE_ROOT"
KERNEL_MODS="$CACHE_ROOT/kernel/modules"
OUT_INITRD="$(abs_path "${1:-$CACHE_ROOT/guest/initramfs.cpio.gz}")"

REQUIRED_MODS=(
  "rng-core.ko"
  "virtio-rng.ko"
  "vsock.ko"
  "vmw_vsock_virtio_transport_common.ko"
  "vmw_vsock_virtio_transport.ko"
  "fuse.ko"
  "virtiofs.ko"
  "virtio_balloon.ko"
  "virtio_blk.ko"
  "crc16.ko"
  "crc32c_generic.ko"
  "libcrc32c.ko"
  "mbcache.ko"
  "jbd2.ko"
  "ext4.ko"
  "failover.ko"
  "net_failover.ko"
  "virtio_net.ko"
  "af_packet.ko"
  "overlay.ko"
  "binfmt_misc.ko"
)

GUEST_BIN=""
if [ -n "${BLOODCRATE_GUEST_INIT:-}" ]; then
  GUEST_BIN="$(abs_path "$BLOODCRATE_GUEST_INIT")"
  if [ ! -f "$GUEST_BIN" ]; then
    echo "[pack-initramfs] configured BLOODCRATE_GUEST_INIT does not exist: $GUEST_BIN" >&2
    exit 1
  fi
elif [ "$IS_APP_BUNDLE" -eq 1 ] && [ -f "$BUNDLED_GUEST_BIN" ]; then
  GUEST_BIN="$BUNDLED_GUEST_BIN"
elif [ -f "$CACHE_ROOT/guest/guest_init" ]; then
  GUEST_BIN="$CACHE_ROOT/guest/guest_init"
elif [ -f "$ROOT/dist/guest_init" ]; then
  GUEST_BIN="$ROOT/dist/guest_init"
else
  echo "[pack-initramfs] missing prebuilt static ARM64 guest_init binary" >&2
  echo "[pack-initramfs] reinstall BloodCrate.app, set BLOODCRATE_GUEST_INIT, or build from source with ./scripts/vm/build-guest-initramfs.sh" >&2
  exit 1
fi

GUEST_FILE_INFO="$(file "$GUEST_BIN")"
if ! grep -q "ARM aarch64.*statically linked" <<<"$GUEST_FILE_INFO"; then
  echo "[pack-initramfs] expected static aarch64 ELF binary for guest_init, got: $GUEST_FILE_INFO" >&2
  exit 1
fi

if [ -f "$FETCH_KERNEL_SCRIPT" ] && [ -x "$FETCH_KERNEL_SCRIPT" ]; then
  "$FETCH_KERNEL_SCRIPT"
fi

for mod in "${REQUIRED_MODS[@]}"; do
  if [ ! -f "$KERNEL_MODS/$mod" ] || [ ! -s "$KERNEL_MODS/$mod" ]; then
    echo "[pack-initramfs] missing or empty required kernel module $KERNEL_MODS/$mod (run fetch-kernel.sh first)" >&2
    exit 1
  fi
done

mkdir -p "$(dirname "$OUT_INITRD")"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/bloodcrate-initrd.XXXXXX")"
TMP_INITRD="${OUT_INITRD}.tmp.$$"
cleanup() {
  rm -rf "$STAGE" "$TMP_INITRD"
}
trap cleanup EXIT

mkdir -p "$STAGE/proc" "$STAGE/sys" "$STAGE/dev" "$STAGE/tmp" "$STAGE/run" "$STAGE/mnt/host" "$STAGE/mnt/root" "$STAGE/lib/modules"
cp "$GUEST_BIN" "$STAGE/init"
chmod 0755 "$STAGE/init"
for mod in "${REQUIRED_MODS[@]}"; do
  cp "$KERNEL_MODS/$mod" "$STAGE/lib/modules/$mod"
done

(
  cd "$STAGE"
  find . | LC_ALL=C sort | cpio -o -H newc --quiet | gzip -9 > "$TMP_INITRD"
)

mv "$TMP_INITRD" "$OUT_INITRD"
INITRD_BYTES="$(wc -c < "$OUT_INITRD" | tr -d ' ')"
echo "[pack-initramfs] packed $OUT_INITRD (${INITRD_BYTES} bytes, ${#REQUIRED_MODS[@]} kernel modules)"
