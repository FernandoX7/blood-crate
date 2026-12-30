#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Reproducibly assembles a pinned-SHA-256 Alpine v3.22 ARM64 ext4 rootfs image containing
# containerd + runc + dockerd + iptables + kmod + iproute2 outside Git.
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
PACK_INITRD_SCRIPT="$SCRIPT_DIR/pack-initramfs.sh"
BUILD_INITRD_SCRIPT="$SCRIPT_DIR/build-guest-initramfs.sh"

IS_APP_BUNDLE=0
BUNDLE_VMM=""
BUNDLE_GUEST_INIT=""
if [ "$(basename "$ROOT")" = "Resources" ] && [ "$(basename "$(dirname "$ROOT")")" = "Contents" ] && [ ! -f "$ROOT/workspace.blood" ]; then
  IS_APP_BUNDLE=1
  BUNDLE_VMM="$(dirname "$ROOT")/MacOS/bloodcrate-vmm"
  BUNDLE_GUEST_INIT="$ROOT/guest/guest_init"
fi

abs_path() {
  case "$1" in
    /*) printf '%s\n' "$1" ;;
    *) printf '%s/%s\n' "$(pwd)" "$1" ;;
  esac
}

is_exec_file() {
  [ -f "$1" ] && [ -x "$1" ]
}

CACHE_ROOT="$(abs_path "${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}")"
export BLOODCRATE_CACHE_DIR="$CACHE_ROOT"
DL_DIR="$CACHE_ROOT/downloads/rootfs-apks"
KERNEL_APK_NAME="linux-virt-6.12.123-r0.apk"
KERNEL_APK_SHA="0f83056e9cdd366f7e75eba4dc738c823b573d04c194a4c196285f351b4878ea"
KERNEL_APK="$CACHE_ROOT/downloads/$KERNEL_APK_NAME"

KERNEL_EXPLICIT=0
if [ -n "${BLOODCRATE_KERNEL:-}" ]; then
  KERNEL_IMG="$(abs_path "$BLOODCRATE_KERNEL")"
  KERNEL_EXPLICIT=1
else
  KERNEL_IMG="$CACHE_ROOT/kernel/Image"
fi
INITRD_EXPLICIT=0
if [ -n "${BLOODCRATE_INITRD:-}" ]; then
  INITRD="$(abs_path "$BLOODCRATE_INITRD")"
  INITRD_EXPLICIT=1
else
  INITRD="$CACHE_ROOT/guest/initramfs.cpio.gz"
fi
VMM_BIN_EXPLICIT=0
if [ -n "${BLOODCRATE_VMM_BIN:-}" ]; then
  VMM_BIN="$(abs_path "$BLOODCRATE_VMM_BIN")"
  VMM_BIN_EXPLICIT=1
elif [ "$IS_APP_BUNDLE" -eq 1 ]; then
  VMM_BIN="$BUNDLE_VMM"
else
  VMM_BIN="$ROOT/dist/bloodcrate-vmm"
fi
OUT_IMG="$(abs_path "${1:-$CACHE_ROOT/rootfs/rootfs.raw}")"
DISK_GIB="${BLOODCRATE_DISK_GIB:-16}"
FORCE_REBUILD="${BLOODCRATE_REBUILD_ROOTFS:-0}"

BASE_URL="https://dl-cdn.alpinelinux.org/alpine/v3.22"

# Pinned Alpine v3.22 aarch64 packages: repo|filename|sha256
ROOTFS_APKS=(
  "main|alpine-baselayout-3.7.0-r0.apk|6b2835018a30ee4e1b393023e0c82d8123c3e888ae35c08d286ef3ced2dbb1f4"
  "main|alpine-baselayout-data-3.7.0-r0.apk|70b62e71b23aec75a35c1c174d9f1eb99cce47de8b103f18f72f0bb87f81e913"
  "main|alpine-keys-2.5-r0.apk|2e4c85ae16cabeb53b4145006f883bf8e57d454bd3faff14d35ec7d8a0d05b1a"
  "main|apk-tools-static-2.14.15-r0.apk|6f3a5e41df67d94142c57cdad0fbe9077517a8992f3e5e23d55d5482cda63bc9"
  "main|busybox-1.37.0-r24.apk|8771168337e078615fee25a7133e8198f189659b9d7dbc5960747af1b6a446c7"
  "main|busybox-binsh-1.37.0-r24.apk|4eea396b5b23f40d6eaa74c2526c6524111b020d3c0688099350b49ccb47516c"
  "main|ca-certificates-20261020-r0.apk|dccb394d104e7dcefa64101131119fbf0a674d75e0c6913daea7dace9eb2ea27"
  "main|ca-certificates-bundle-20261020-r0.apk|eb15a8dba0e6ae8c540d172836d44fe058d6c64adc4a2fca5d2c6eaffa015f1c"
  "community|containerd-2.1.5-r2.apk|963e1c79c6439e23afbb085428d6466fa684921bacfc4f39dc0e667b044b7669"
  "community|docker-engine-28.3.3-r5.apk|ea07b9c3e707fa12920e1501d14bf702ee19af56f21634356af4311a02384aad"
  "main|e2fsprogs-1.47.2-r2.apk|3f57194ef8a75326d95ea2ab72ef92a82349230b1686c988c09e7ee869a1d24f"
  "main|e2fsprogs-libs-1.47.2-r2.apk|43118bb26b5b631affeca249dc394055b14240f40a1754b093322bf9f1623344"
  "main|iproute2-minimal-6.15.0-r0.apk|ce97b56e3fc4f0e9a38fdd82f94eb44bfa24d60be62dfee997b74b0f0b9cc75d"
  "main|iptables-1.8.11-r1.apk|0a10fe634e3525082a1219487cd044d987ac4a55ed5aa551bf758e81223e1cfb"
  "main|kmod-34.2-r0.apk|f59c74b14df90a624cf912c7ae5fc67ca8d6fe661d83cd1f4117cdb56fa41da1"
  "main|libblkid-2.41.6-r1.apk|76a8fbfae2ab5ff50c7f30e22812c403a2d9375de85a0a0f2c288ab906d24fb4"
  "main|libcap2-2.78-r0.apk|de209aee8b76946849bff6bd97151c6af20889be5a96a2e28f9899255e252e3f"
  "main|libcom_err-1.47.2-r2.apk|f0f5ea8a160fe0ff6d0b18eff222f80a6a83eb1ca6abb913db7a902d5bd25c43"
  "main|libcrypto3-3.5.10-r0.apk|a22ab2d4e0413ea6ac2d2050b84c7ac609b581d1ecdb3abbc86a350c5fc37c64"
  "main|libeconf-0.6.3-r0.apk|cdd4311aff72d53056134468b68a68f22829f995627b434d2f88960884319de9"
  "main|libelf-0.193-r0.apk|cbc2cbd52e27a381f17892392417fecfbeaba354479d3acd923cf57967d1b25a"
  "main|libip4tc-1.8.11-r1.apk|6418c50ff5287f6aca02ba7d8baab7cfe729a898793c9a8856cf8975b3f759c2"
  "main|libip6tc-1.8.11-r1.apk|48ec17436d0e6fd754c8eb50862b5604e86e80ac7d19d7c7a48f9f622f305306"
  "main|libmnl-1.0.5-r2.apk|213a7e87553bed3d9159b2e74d2627885c259883e61714b357949ca806eb1f8d"
  "main|libnftnl-1.2.9-r0.apk|6912a5d56b31d3365b8dd0d6339bd70a2bfc9e25dab0c387f77174113c43e664"
  "main|libseccomp-2.6.2-r0.apk|b215f208ebd74a1704bf3f7f796bc2f424c56c5e39cfcc6f9273ae66a714e0bf"
  "main|libuuid-2.41.6-r1.apk|24e944e8270c0626a0c2083bcdd4f3ee636923ca1f86fc32caa22c5462ce26b9"
  "main|libxtables-1.8.11-r1.apk|e84f0d6b69d4318f297056d00ccbe433e6c7d163fe6767405e373248c42e3e88"
  "main|musl-1.2.5-r13.apk|d616c430bcbe0bf452b7f6ea2669f2cad14e85644a7599f4f495115d021742ef"
  "community|runc-1.3.7-r0.apk|0a8419371b6280df5336a37bca9952439cb1618a62431f0ecbfaadf8db206c13"
  "community|tini-static-0.19.0-r3.apk|b16167b87355ea675d0bbba2dc2ad6bf537edd97e73c4a1a2ed720f23e85c877"
  "main|xz-libs-5.8.5-r0.apk|7ada1c654d85dda5a9569defad0d243cf560a127e0211fd6e50a3c95f40e76d6"
  "main|zlib-1.4-r0.apk|279972bab4f817182d9617984880bc29471f1d3016f92265be10d71e6f95ca74"
  "main|zstd-libs-1.6.0-r1.apk|0d614fab1cf67b1a1258c979a6d3e9875084731ada7bfd499090f083ca506bed"
)

if [ -s "$OUT_IMG" ] && [ "$FORCE_REBUILD" != "1" ]; then
  echo "[build-rootfs] ready: $OUT_IMG"
  exit 0
fi

has_prebuilt_guest_init() {
  if [ -n "${BLOODCRATE_GUEST_INIT:-}" ]; then
    [ -f "$BLOODCRATE_GUEST_INIT" ]
    return
  fi
  [ -n "$BUNDLE_GUEST_INIT" ] && [ -f "$BUNDLE_GUEST_INIT" ] && return 0
  [ -f "$CACHE_ROOT/guest/guest_init" ] && return 0
  [ -f "$ROOT/dist/guest_init" ] && return 0
  return 1
}

if [ "$VMM_BIN_EXPLICIT" -eq 1 ] && ! is_exec_file "$VMM_BIN"; then
  echo "[build-rootfs] configured BLOODCRATE_VMM_BIN is not an executable file: $VMM_BIN" >&2
  exit 1
fi
if [ "$IS_APP_BUNDLE" -eq 1 ] && ! is_exec_file "$VMM_BIN"; then
  echo "[build-rootfs] missing bundled bloodcrate-vmm at $VMM_BIN (set BLOODCRATE_VMM_BIN or reinstall BloodCrate.app)" >&2
  exit 1
fi
if [ "$KERNEL_EXPLICIT" -eq 1 ] && [ ! -s "$KERNEL_IMG" ]; then
  echo "[build-rootfs] configured BLOODCRATE_KERNEL does not exist or is empty: $KERNEL_IMG" >&2
  exit 1
fi
if [ "$INITRD_EXPLICIT" -eq 1 ] && [ ! -s "$INITRD" ]; then
  echo "[build-rootfs] configured BLOODCRATE_INITRD does not exist or is empty: $INITRD" >&2
  exit 1
fi
if [ -n "${BLOODCRATE_GUEST_INIT:-}" ] && [ ! -s "$BLOODCRATE_GUEST_INIT" ]; then
  echo "[build-rootfs] configured BLOODCRATE_GUEST_INIT does not exist or is empty: $BLOODCRATE_GUEST_INIT" >&2
  exit 1
fi
if [ ! -s "$INITRD" ]; then
  if ! (is_exec_file "$PACK_INITRD_SCRIPT" && has_prebuilt_guest_init) && ! (is_exec_file "$BUILD_INITRD_SCRIPT" && [ -f "$ROOT/workspace.blood" ]); then
    echo "[build-rootfs] missing guest initramfs at $INITRD and no bundled guest_init or source checkout found" >&2
    exit 1
  fi
fi
if ! is_exec_file "$VMM_BIN" && { [ ! -f "$ROOT/workspace.blood" ] || ! is_exec_file "$ROOT/scripts/codesign-vmm.sh"; }; then
  echo "[build-rootfs] missing bloodcrate-vmm at $VMM_BIN (set BLOODCRATE_VMM_BIN to an executable bloodcrate-vmm binary)" >&2
  exit 1
fi

if [ "$KERNEL_EXPLICIT" -eq 0 ]; then
  if is_exec_file "$FETCH_KERNEL_SCRIPT"; then
    "$FETCH_KERNEL_SCRIPT"
  elif [ ! -s "$KERNEL_IMG" ]; then
    echo "[build-rootfs] missing helper script $FETCH_KERNEL_SCRIPT and cached kernel image ($KERNEL_IMG)" >&2
    exit 1
  fi
fi
if [ ! -s "$KERNEL_IMG" ]; then
  echo "[build-rootfs] missing kernel image at $KERNEL_IMG" >&2
  exit 1
fi

if [ ! -s "$INITRD" ]; then
  if is_exec_file "$PACK_INITRD_SCRIPT" && has_prebuilt_guest_init; then
    "$PACK_INITRD_SCRIPT" "$INITRD"
  else
    "$BUILD_INITRD_SCRIPT"
  fi
fi
if [ ! -s "$INITRD" ]; then
  echo "[build-rootfs] guest initramfs was not produced at $INITRD" >&2
  exit 1
fi
if ! is_exec_file "$VMM_BIN"; then
  if ! command -v blood >/dev/null 2>&1; then
    echo "[build-rootfs] missing bloodcrate-vmm at $VMM_BIN and blood toolchain is not in PATH (set BLOODCRATE_VMM_BIN)" >&2
    exit 1
  fi
  (
    cd "$ROOT"
    mkdir -p "$ROOT/dist"
    blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o "$VMM_BIN"
    "$ROOT/scripts/codesign-vmm.sh" "$VMM_BIN"
  )
fi

mkdir -p "$(dirname "$KERNEL_APK")" "$DL_DIR" "$(dirname "$OUT_IMG")"

ACTIVE_TMP=""
STAGE=""
TMP_IMG=""
cleanup() {
  [ -n "$ACTIVE_TMP" ] && rm -f "$ACTIVE_TMP"
  [ -n "$STAGE" ] && rm -rf "$STAGE"
  [ -n "$TMP_IMG" ] && rm -f "$TMP_IMG"
}
trap cleanup EXIT

if [ ! -f "$KERNEL_APK" ] || [ ! -s "$KERNEL_APK" ]; then
  echo "[build-rootfs] downloading main/$KERNEL_APK_NAME"
  ACTIVE_TMP="${KERNEL_APK}.tmp.$$"
  curl -fsSL --retry 3 -o "$ACTIVE_TMP" "$BASE_URL/main/aarch64/$KERNEL_APK_NAME"
  mv "$ACTIVE_TMP" "$KERNEL_APK"
  ACTIVE_TMP=""
fi
got_ksha="$(shasum -a 256 "$KERNEL_APK" | awk '{print $1}')"
if [ "$got_ksha" != "$KERNEL_APK_SHA" ]; then
  echo "[build-rootfs] SHA-256 mismatch for $KERNEL_APK_NAME: expected $KERNEL_APK_SHA got $got_ksha" >&2
  rm -f "$KERNEL_APK"
  exit 1
fi

for entry in "${ROOTFS_APKS[@]}"; do
  IFS='|' read -r repo pkg expected_sha <<< "$entry"
  dst="$DL_DIR/$pkg"
  if [ ! -f "$dst" ] || [ ! -s "$dst" ]; then
    echo "[build-rootfs] downloading $repo/$pkg"
    ACTIVE_TMP="${dst}.tmp.$$"
    curl -fsSL --retry 3 -o "$ACTIVE_TMP" "$BASE_URL/$repo/aarch64/$pkg"
    mv "$ACTIVE_TMP" "$dst"
    ACTIVE_TMP=""
  fi
  got_sha="$(shasum -a 256 "$dst" | awk '{print $1}')"
  if [ "$got_sha" != "$expected_sha" ]; then
    echo "[build-rootfs] SHA-256 mismatch for $pkg: expected $expected_sha got $got_sha" >&2
    rm -f "$dst"
    exit 1
  fi
done
echo "[build-rootfs] verified all ${#ROOTFS_APKS[@]} pinned Alpine v3.22 aarch64 APKs"

STAGE="$(mktemp -d)"
TMP_IMG="${OUT_IMG}.tmp.$$"

BOOTROOT="$STAGE/bootroot"
mkdir -p "$BOOTROOT/proc" "$BOOTROOT/sys" "$BOOTROOT/dev" "$BOOTROOT/tmp" "$BOOTROOT/run" "$BOOTROOT/mnt/target" "$BOOTROOT/apks"

for base_pkg in \
  musl-1.2.5-r13.apk \
  busybox-1.37.0-r24.apk \
  busybox-binsh-1.37.0-r24.apk \
  apk-tools-static-2.14.15-r0.apk \
  e2fsprogs-1.47.2-r2.apk \
  e2fsprogs-libs-1.47.2-r2.apk \
  libblkid-2.41.6-r1.apk \
  libeconf-0.6.3-r0.apk \
  libcom_err-1.47.2-r2.apk \
  libuuid-2.41.6-r1.apk \
  alpine-baselayout-3.7.0-r0.apk
do
  tar -xzf "$DL_DIR/$base_pkg" -C "$BOOTROOT" --exclude='.PKGINFO' --exclude='.SIGN*' --exclude='.pre-*' --exclude='.post-*' --exclude='.trigger' 2>/dev/null || true
done

mkdir -p "$BOOTROOT/bin" "$BOOTROOT/sbin"
for cmd in sh mount umount mkdir cp mv rm ln ls cat echo chmod sync tar gzip awk sed seq sleep; do
  ln -sf /bin/busybox "$BOOTROOT/bin/$cmd"
done

for entry in "${ROOTFS_APKS[@]}"; do
  IFS='|' read -r _ pkg _ <<< "$entry"
  cp "$DL_DIR/$pkg" "$BOOTROOT/apks/$pkg"
done
cp "$KERNEL_APK" "$BOOTROOT/apks/linux-virt-6.12.123-r0.apk"

cat > "$BOOTROOT/bootstrap.sh" <<'EOF'
#!/bin/sh
set -eu
echo "[bootstrap] formatting /dev/vda as ext4..."
/sbin/mke2fs -t ext4 -F -O ^metadata_csum_seed -L bloodcrate-root /dev/vda
mount -t ext4 /dev/vda /mnt/target

mkdir -p /mnt/target/etc/apk /mnt/target/proc /mnt/target/sys /mnt/target/dev \
  /mnt/target/dev/pts /mnt/target/dev/shm /mnt/target/run /mnt/target/tmp \
  /mnt/target/var/log /mnt/target/var/lib/docker /mnt/target/var/lib/containerd \
  /mnt/target/mnt/host /mnt/target/mnt/hosthome /mnt/target/mnt/hosttmp /mnt/target/mnt/hosttmpdir /mnt/target/mnt/rosetta

echo "[bootstrap] installing pinned Alpine v3.22 packages offline..."
/sbin/apk.static --root /mnt/target --initdb --no-network --allow-untrusted --no-cache add \
  /apks/musl-*.apk \
  /apks/alpine-baselayout-*.apk \
  /apks/alpine-keys-*.apk \
  /apks/busybox-*.apk \
  /apks/ca-certificates-*.apk \
  /apks/libcrypto3-*.apk \
  /apks/zlib-*.apk \
  /apks/zstd-libs-*.apk \
  /apks/xz-libs-*.apk \
  /apks/libcap2-*.apk \
  /apks/libelf-*.apk \
  /apks/libeconf-*.apk \
  /apks/libmnl-*.apk \
  /apks/libnftnl-*.apk \
  /apks/libip4tc-*.apk \
  /apks/libip6tc-*.apk \
  /apks/libxtables-*.apk \
  /apks/libseccomp-*.apk \
  /apks/libblkid-*.apk \
  /apks/libcom_err-*.apk \
  /apks/libuuid-*.apk \
  /apks/e2fsprogs-*.apk \
  /apks/kmod-*.apk \
  /apks/iproute2-minimal-*.apk \
  /apks/iptables-*.apk \
  /apks/tini-static-*.apk \
  /apks/runc-*.apk \
  /apks/containerd-*.apk \
  /apks/docker-engine-*.apk

echo "[bootstrap] unpacking kernel modules..."
tar -xzf /apks/linux-virt-6.12.123-r0.apk -C /mnt/target lib/modules 2>/dev/null || true

# Ensure busybox applets & /sbin/modprobe links are clean.
/mnt/target/bin/busybox --install -s /mnt/target/bin 2>/dev/null || true
if [ ! -e /mnt/target/usr/bin/docker-init ] && [ -e /mnt/target/sbin/tini-static ]; then
  ln -sf /sbin/tini-static /mnt/target/usr/bin/docker-init
fi

cat > /mnt/target/etc/hostname <<'H_EOF'
bloodcrate
H_EOF

cat > /mnt/target/etc/hosts <<'HOSTS_EOF'
127.0.0.1 localhost bloodcrate
::1       localhost ip6-localhost ip6-loopback
HOSTS_EOF

cat > /mnt/target/etc/profile <<'PROF_EOF'
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export PS1="bloodcrate:\w# "
PROF_EOF

mkdir -p /mnt/target/etc/docker
cat > /mnt/target/etc/docker/daemon.json <<'DJ_EOF'
{
  "storage-driver": "overlay2",
  "data-root": "/var/lib/docker",
  "iptables": true,
  "ip-masq": true,
  "features": {
    "buildkit": true
  }
}
DJ_EOF

# Ensure docker group exists for dockerd.
if ! grep -q '^docker:' /mnt/target/etc/group 2>/dev/null; then
  echo 'docker:x:101:root' >> /mnt/target/etc/group
fi

sync
umount /mnt/target
sync
echo "[bootstrap] ext4 rootfs complete"
EOF
chmod 0755 "$BOOTROOT/bootstrap.sh"

dd if=/dev/zero of="$TMP_IMG" bs=1048576 count=0 seek=$((DISK_GIB * 1024)) 2>/dev/null

echo "[build-rootfs] booting short-lived ARM64 Linux VM to populate ${DISK_GIB} GiB APFS sparse ext4 image..."
"$VMM_BIN" \
  --kernel "$KERNEL_IMG" \
  --initrd "$INITRD" \
  --cmdline "console=hvc0 rdinit=/init quiet init_on_alloc=0 bloodcrate_bootstrap=1" \
  --share-dir "$BOOTROOT" \
  --share-tag bloodcrate \
  --disk "$TMP_IMG" \
  --cpus 4 \
  --memory-mib 1024 \
  --wait-marker "BLOODCRATE_BOOTSTRAP_DONE" \
  --wait-timeout-ms 120000

mv "$TMP_IMG" "$OUT_IMG"
ALLOC_KB="$(du -k "$OUT_IMG" | awk '{print $1}')"
echo "[build-rootfs] assembled $OUT_IMG (logical ${DISK_GIB} GiB, APFS physical ${ALLOC_KB} KiB)"
