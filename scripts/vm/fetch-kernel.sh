#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Downloads and extracts a pinned Alpine v3.22 ARM64 linux-virt kernel Image and required boot modules.
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
DL_DIR="$CACHE_ROOT/downloads"
KERNEL_DIR="$CACHE_ROOT/kernel"
MOD_DIR="$KERNEL_DIR/modules"

BASE_URL="https://dl-cdn.alpinelinux.org/alpine/v3.22/main/aarch64"
KERNEL_PKG="linux-virt-6.12.123-r0.apk"
KERNEL_SHA="0f83056e9cdd366f7e75eba4dc738c823b573d04c194a4c196285f351b4878ea"
KVER="6.12.123-0-virt"

BOOT_MODS=(
  "kernel/drivers/char/hw_random/rng-core.ko.gz"
  "kernel/drivers/char/hw_random/virtio-rng.ko.gz"
  "kernel/net/vmw_vsock/vsock.ko.gz"
  "kernel/net/vmw_vsock/vmw_vsock_virtio_transport_common.ko.gz"
  "kernel/net/vmw_vsock/vmw_vsock_virtio_transport.ko.gz"
  "kernel/fs/fuse/fuse.ko.gz"
  "kernel/fs/fuse/virtiofs.ko.gz"
  "kernel/drivers/virtio/virtio_balloon.ko.gz"
  "kernel/drivers/block/virtio_blk.ko.gz"
  "kernel/lib/crc16.ko.gz"
  "kernel/crypto/crc32c_generic.ko.gz"
  "kernel/lib/libcrc32c.ko.gz"
  "kernel/fs/mbcache.ko.gz"
  "kernel/fs/jbd2/jbd2.ko.gz"
  "kernel/fs/ext4/ext4.ko.gz"
  "kernel/net/core/failover.ko.gz"
  "kernel/drivers/net/net_failover.ko.gz"
  "kernel/drivers/net/virtio_net.ko.gz"
  "kernel/net/packet/af_packet.ko.gz"
  "kernel/fs/overlayfs/overlay.ko.gz"
  "kernel/fs/binfmt_misc.ko.gz"
)

mkdir -p "$DL_DIR" "$MOD_DIR"

all_ready=1
if [ ! -f "$KERNEL_DIR/Image" ]; then
  all_ready=0
fi
for rel in "${BOOT_MODS[@]}"; do
  base="$(basename "$rel" .gz)"
  if [ ! -f "$MOD_DIR/$base" ]; then
    all_ready=0
    break
  fi
done
if [ "$all_ready" -eq 1 ]; then
  echo "[fetch-kernel] ready: $KERNEL_DIR/Image (${#BOOT_MODS[@]} modules)"
  exit 0
fi

APK="$DL_DIR/$KERNEL_PKG"
if [ ! -f "$APK" ]; then
  echo "[fetch-kernel] downloading $KERNEL_PKG"
  curl -fsSL --retry 3 -o "$APK.tmp" "$BASE_URL/$KERNEL_PKG"
  mv "$APK.tmp" "$APK"
fi

GOT_SHA="$(shasum -a 256 "$APK" | awk '{print $1}')"
if [ "$GOT_SHA" != "$KERNEL_SHA" ]; then
  echo "[fetch-kernel] SHA-256 mismatch for $KERNEL_PKG: expected $KERNEL_SHA got $GOT_SHA" >&2
  rm -f "$APK"
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

TAR_ENTRIES=("boot/vmlinuz-virt")
for rel in "${BOOT_MODS[@]}"; do
  TAR_ENTRIES+=("lib/modules/$KVER/$rel")
done
tar -xzf "$APK" -C "$TMP_DIR" "${TAR_ENTRIES[@]}" 2>/dev/null || true

python3 - "$TMP_DIR/boot/vmlinuz-virt" "$KERNEL_DIR/Image" <<'PY'
import gzip, pathlib, struct, sys

zimg = pathlib.Path(sys.argv[1]).read_bytes()
if zimg[4:8] != b"zimg":
    raise SystemExit("unexpected kernel header: expected EFI zimg")
off, sz = struct.unpack_from("<II", zimg, 8)
img = gzip.decompress(zimg[off : off + sz])
if img[56:60] != b"ARMd":
    raise SystemExit("extracted kernel missing ARM64 Image magic")
dst = pathlib.Path(sys.argv[2])
tmp = dst.with_suffix(".tmp")
tmp.write_bytes(img)
tmp.replace(dst)
print(f"[fetch-kernel] extracted ARM64 Image ({len(img)} bytes)")
PY

for rel in "${BOOT_MODS[@]}"; do
  src="$TMP_DIR/lib/modules/$KVER/$rel"
  base="$(basename "$rel" .gz)"
  gzip -dc "$src" > "$MOD_DIR/$base.tmp"
  mv "$MOD_DIR/$base.tmp" "$MOD_DIR/$base"
done

echo "[fetch-kernel] ready: $KERNEL_DIR/Image + ${#BOOT_MODS[@]} modules"
