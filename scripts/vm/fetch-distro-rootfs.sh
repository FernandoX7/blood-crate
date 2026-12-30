#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Reproducibly fetches pinned-SHA-256 ARM64 Linux distro minirootfs archives
# (alpine, debian, ubuntu) and assembles 16 GiB APFS sparse ext4 base images outside Git.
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
DISTRO_RAW="${1:-}"
if [ -z "$DISTRO_RAW" ]; then
  echo "Usage: $0 <alpine|debian|ubuntu> [out_img]" >&2
  exit 2
fi
DISTRO="$(printf '%s' "$DISTRO_RAW" | tr '[:upper:]' '[:lower:]')"
case "$DISTRO" in
  alpine|debian|ubuntu) ;;
  *)
    echo "[fetch-distro] unsupported distro '$DISTRO' (expected: alpine, debian, ubuntu)" >&2
    exit 2
    ;;
esac

CACHE_ROOT="$(abs_path "${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}")"
export BLOODCRATE_CACHE_DIR="$CACHE_ROOT"
DL_ROOTFS="$CACHE_ROOT/downloads/rootfs-apks"
DL_MACHINE="$CACHE_ROOT/downloads/machine-apks"
DL_DISTRO="$CACHE_ROOT/downloads/distro-images"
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
OUT_IMG="$(abs_path "${2:-$CACHE_ROOT/machines/base-${DISTRO}.raw}")"
DISK_GIB="${BLOODCRATE_MACHINE_DISK_GIB:-16}"
FORCE_REBUILD="${BLOODCRATE_REBUILD_DISTRO:-0}"

if [ -s "$OUT_IMG" ] && [ "$FORCE_REBUILD" != "1" ]; then
  echo "[fetch-distro] ready: $OUT_IMG"
  exit 0
fi

ALPINE_BASE_URL="https://dl-cdn.alpinelinux.org/alpine/v3.22/main/aarch64"

# Minimal pinned Alpine v3.22 bootstrap tools for formatting ext4 inside the ephemeral VM.
BOOTSTRAP_APKS=(
  "musl-1.2.5-r13.apk|d616c430bcbe0bf452b7f6ea2669f2cad14e85644a7599f4f495115d021742ef"
  "alpine-baselayout-3.7.0-r0.apk|6b2835018a30ee4e1b393023e0c82d8123c3e888ae35c08d286ef3ced2dbb1f4"
  "busybox-1.37.0-r24.apk|8771168337e078615fee25a7133e8198f189659b9d7dbc5960747af1b6a446c7"
  "busybox-binsh-1.37.0-r24.apk|4eea396b5b23f40d6eaa74c2526c6524111b020d3c0688099350b49ccb47516c"
  "apk-tools-static-2.14.15-r0.apk|6f3a5e41df67d94142c57cdad0fbe9077517a8992f3e5e23d55d5482cda63bc9"
  "e2fsprogs-1.47.2-r2.apk|3f57194ef8a75326d95ea2ab72ef92a82349230b1686c988c09e7ee869a1d24f"
  "e2fsprogs-libs-1.47.2-r2.apk|43118bb26b5b631affeca249dc394055b14240f40a1754b093322bf9f1623344"
  "libblkid-2.41.6-r1.apk|76a8fbfae2ab5ff50c7f30e22812c403a2d9375de85a0a0f2c288ab906d24fb4"
  "libeconf-0.6.3-r0.apk|cdd4311aff72d53056134468b68a68f22829f995627b434d2f88960884319de9"
  "libcom_err-1.47.2-r2.apk|f0f5ea8a160fe0ff6d0b18eff222f80a6a83eb1ca6abb913db7a902d5bd25c43"
  "libuuid-2.41.6-r1.apk|24e944e8270c0626a0c2083bcdd4f3ee636923ca1f86fc32caa22c5462ce26b9"
  "libcrypto3-3.5.10-r0.apk|a22ab2d4e0413ea6ac2d2050b84c7ac609b581d1ecdb3abbc86a350c5fc37c64"
  "zlib-1.4-r0.apk|279972bab4f817182d9617984880bc29471f1d3016f92265be10d71e6f95ca74"
)

# Pinned Alpine v3.22 OpenSSH client + server APKs for zero-config SSH + ssh-add in Alpine machines.
ALPINE_SSH_APKS=(
  "ncurses-terminfo-base-6.5_p20250503-r0.apk|3d37403e0b5ab9eb0c1ce269444e4a385faec9fe6af452c1c6956806b13d2bd6"
  "libncursesw-6.5_p20250503-r0.apk|419b375e8a4345e7172b1f0f3a3c57db61374f5408cdb875d9e860bd4c243aca"
  "libedit-20250104.3.1-r1.apk|2efe96a11315c8d3693da1c2546a7441935a94749326c148ad0325ad5f9cb039"
  "libssl3-3.5.10-r0.apk|2a45d4a4023329815c6fc1c4a18ad59584f00b9cd82a8d64b90519b1034ab399"
  "openssh-keygen-10.0_p1-r12.apk|eee7a0f2e210836112fe827a6d78910dd3a5a0db31fc818c17a9b393cc4f642b"
  "openssh-client-common-10.0_p1-r12.apk|f6e855b5ac2f3221dea0f102adf539f35f7747767b28a424d445a4d0f04d9174"
  "openssh-client-default-10.0_p1-r12.apk|b4da452b01c268abf2dbba92985cb8afb3e8e4d239532a4a934f4201f694858b"
  "openssh-server-common-10.0_p1-r12.apk|9af1caff97ea549b38bc072da75d35c9f5acfba0d6987f120ff3fc2b752c95a6"
  "openssh-server-10.0_p1-r12.apk|e26c116d1b1e8f33ef4e9e500b16902c9143b7fc60a4c9c27075331713885d8d"
)

ACTIVE_TMP=""
STAGE=""
TMP_IMG=""
cleanup() {
  [ -n "$ACTIVE_TMP" ] && rm -f "$ACTIVE_TMP"
  [ -n "$STAGE" ] && rm -rf "$STAGE"
  [ -n "$TMP_IMG" ] && rm -f "$TMP_IMG"
}
trap cleanup EXIT

verify_fetch() {
  local url="$1"
  local dst="$2"
  local expected="$3"
  if [ ! -f "$dst" ] || [ ! -s "$dst" ]; then
    echo "[fetch-distro] downloading $(basename "$dst")"
    ACTIVE_TMP="${dst}.tmp.$$"
    curl -fsSL --retry 3 -o "$ACTIVE_TMP" "$url"
    mv "$ACTIVE_TMP" "$dst"
    ACTIVE_TMP=""
  fi
  local got
  got="$(shasum -a 256 "$dst" | awk '{print $1}')"
  if [ "$got" != "$expected" ]; then
    echo "[fetch-distro] SHA-256 mismatch for $(basename "$dst"): expected $expected got $got" >&2
    rm -f "$dst"
    exit 1
  fi
}

is_exec_file() {
  [ -f "$1" ] && [ -x "$1" ]
}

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
  echo "[fetch-distro] configured BLOODCRATE_VMM_BIN is not an executable file: $VMM_BIN" >&2
  exit 1
fi
if [ "$IS_APP_BUNDLE" -eq 1 ] && ! is_exec_file "$VMM_BIN"; then
  echo "[fetch-distro] missing bundled bloodcrate-vmm at $VMM_BIN (set BLOODCRATE_VMM_BIN or reinstall BloodCrate.app)" >&2
  exit 1
fi
if [ "$KERNEL_EXPLICIT" -eq 1 ] && [ ! -s "$KERNEL_IMG" ]; then
  echo "[fetch-distro] configured BLOODCRATE_KERNEL does not exist or is empty: $KERNEL_IMG" >&2
  exit 1
fi
if [ "$INITRD_EXPLICIT" -eq 1 ] && [ ! -s "$INITRD" ]; then
  echo "[fetch-distro] configured BLOODCRATE_INITRD does not exist or is empty: $INITRD" >&2
  exit 1
fi
if [ -n "${BLOODCRATE_GUEST_INIT:-}" ] && [ ! -s "$BLOODCRATE_GUEST_INIT" ]; then
  echo "[fetch-distro] configured BLOODCRATE_GUEST_INIT does not exist or is empty: $BLOODCRATE_GUEST_INIT" >&2
  exit 1
fi
if [ ! -s "$INITRD" ] && ! (is_exec_file "$PACK_INITRD_SCRIPT" && has_prebuilt_guest_init) && ! (is_exec_file "$BUILD_INITRD_SCRIPT" && [ -f "$ROOT/workspace.blood" ]); then
  echo "[fetch-distro] missing guest initramfs at $INITRD" >&2
  echo "[fetch-distro] reinstall BloodCrate.app, build via ./scripts/vm/build-guest-initramfs.sh from source, set BLOODCRATE_INITRD, or set BLOODCRATE_CACHE_DIR to a populated cache" >&2
  exit 1
fi
if ! is_exec_file "$VMM_BIN" && { [ ! -f "$ROOT/workspace.blood" ] || ! is_exec_file "$ROOT/scripts/codesign-vmm.sh"; }; then
  echo "[fetch-distro] missing bloodcrate-vmm at $VMM_BIN (set BLOODCRATE_VMM_BIN to an executable bloodcrate-vmm binary)" >&2
  exit 1
fi

if [ "$KERNEL_EXPLICIT" -eq 0 ]; then
  if is_exec_file "$FETCH_KERNEL_SCRIPT"; then
    "$FETCH_KERNEL_SCRIPT"
  elif [ ! -s "$KERNEL_IMG" ]; then
    echo "[fetch-distro] missing helper script $FETCH_KERNEL_SCRIPT and cached kernel image ($KERNEL_IMG)" >&2
    exit 1
  fi
fi
if [ ! -s "$KERNEL_IMG" ]; then
  echo "[fetch-distro] missing kernel image at $KERNEL_IMG" >&2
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
  echo "[fetch-distro] guest initramfs was not produced at $INITRD" >&2
  exit 1
fi
if ! is_exec_file "$VMM_BIN"; then
  if ! command -v blood >/dev/null 2>&1; then
    echo "[fetch-distro] missing bloodcrate-vmm at $VMM_BIN and blood toolchain is not in PATH (set BLOODCRATE_VMM_BIN)" >&2
    exit 1
  fi
  (
    cd "$ROOT"
    mkdir -p "$ROOT/dist"
    blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o "$VMM_BIN"
    "$ROOT/scripts/codesign-vmm.sh" "$VMM_BIN"
  )
fi

mkdir -p "$(dirname "$KERNEL_APK")" "$DL_ROOTFS" "$DL_MACHINE" "$DL_DISTRO" "$(dirname "$OUT_IMG")"
verify_fetch "$ALPINE_BASE_URL/$KERNEL_APK_NAME" "$KERNEL_APK" "$KERNEL_APK_SHA"

for entry in "${BOOTSTRAP_APKS[@]}"; do
  IFS='|' read -r pkg sha <<< "$entry"
  verify_fetch "$ALPINE_BASE_URL/$pkg" "$DL_ROOTFS/$pkg" "$sha"
done

case "$DISTRO" in
  alpine)
    TAR_FILE="alpine-minirootfs-3.22.8-aarch64.tar.gz"
    TAR_URL="https://dl-cdn.alpinelinux.org/alpine/v3.22/releases/aarch64/$TAR_FILE"
    TAR_SHA="36091efacd083c1cf5a8c837272530bff4fc72db1fbfdef559f52de0d890bca4"
    for entry in "${ALPINE_SSH_APKS[@]}"; do
      IFS='|' read -r pkg sha <<< "$entry"
      verify_fetch "$ALPINE_BASE_URL/$pkg" "$DL_MACHINE/$pkg" "$sha"
    done
    ;;
  debian)
    TAR_FILE="debian-12-bookworm-slim-arm64.tar.gz"
    TAR_URL="https://raw.githubusercontent.com/debuerreotype/docker-debian-artifacts/c6456e3451089a15330de6fa33c75d47fa1ef247/bookworm/slim/oci/blobs/rootfs.tar.gz"
    TAR_SHA="e8aec582d9747d2837a39db4c7b4a443b1e28562159b1ad600f6237f25b83900"
    ;;
  ubuntu)
    TAR_FILE="ubuntu-base-24.04.5-base-arm64.tar.gz"
    TAR_URL="https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/$TAR_FILE"
    TAR_SHA="a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2"
    ;;
esac

verify_fetch "$TAR_URL" "$DL_DISTRO/$TAR_FILE" "$TAR_SHA"
echo "[fetch-distro] verified $DISTRO ($TAR_FILE)"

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
  tar -xzf "$DL_ROOTFS/$base_pkg" -C "$BOOTROOT" --exclude='.PKGINFO' --exclude='.SIGN*' --exclude='.pre-*' --exclude='.post-*' --exclude='.trigger' 2>/dev/null || true
done

mkdir -p "$BOOTROOT/bin" "$BOOTROOT/sbin"
for cmd in sh mount umount mkdir cp mv rm ln ls cat echo chmod sync tar gzip awk sed seq sleep; do
  ln -sf /bin/busybox "$BOOTROOT/bin/$cmd"
done

cp "$DL_DISTRO/$TAR_FILE" "$BOOTROOT/distro-rootfs.tar.gz"
cp "$KERNEL_APK" "$BOOTROOT/apks/linux-virt-6.12.123-r0.apk"

if [ "$DISTRO" = "alpine" ]; then
  cp "$DL_ROOTFS/libcrypto3-3.5.10-r0.apk" "$BOOTROOT/apks/"
  cp "$DL_ROOTFS/zlib-1.4-r0.apk" "$BOOTROOT/apks/"
  for entry in "${ALPINE_SSH_APKS[@]}"; do
    IFS='|' read -r pkg _ <<< "$entry"
    cp "$DL_MACHINE/$pkg" "$BOOTROOT/apks/$pkg"
  done
fi

cat > "$BOOTROOT/bootstrap.sh" <<EOF
#!/bin/sh
set -eu
echo "[bootstrap-$DISTRO] formatting /dev/vda as ext4..."
/sbin/mke2fs -t ext4 -F -O ^metadata_csum_seed -L bc-$DISTRO /dev/vda
mount -t ext4 /dev/vda /mnt/target

echo "[bootstrap-$DISTRO] extracting verified $DISTRO ARM64 rootfs..."
tar -xzf /distro-rootfs.tar.gz -C /mnt/target

mkdir -p /mnt/target/proc /mnt/target/sys /mnt/target/dev \
  /mnt/target/dev/pts /mnt/target/dev/shm /mnt/target/run /mnt/target/tmp \
  /mnt/target/var/log /mnt/target/etc/profile.d /mnt/target/usr/local/bin \
  /mnt/target/root/.ssh /mnt/target/mnt/host /mnt/target/mnt/hosthome \
  /mnt/target/mnt/hosttmp /mnt/target/mnt/hosttmpdir /mnt/target/mnt/rosetta
chmod 700 /mnt/target/root/.ssh

echo "[bootstrap-$DISTRO] unpacking kernel modules..."
tar -xzf /apks/linux-virt-6.12.123-r0.apk -C /mnt/target lib/modules 2>/dev/null || true

if [ "$DISTRO" = "alpine" ]; then
  echo "[bootstrap-alpine] installing pinned OpenSSH client/server offline..."
  /sbin/apk.static --root /mnt/target --repositories-file /dev/null --no-network --allow-untrusted --no-cache add \
    /apks/libcrypto3-*.apk \
    /apks/zlib-*.apk \
    /apks/ncurses-terminfo-base-*.apk \
    /apks/libncursesw-*.apk \
    /apks/libedit-*.apk \
    /apks/libssl3-*.apk \
    /apks/openssh-keygen-*.apk \
    /apks/openssh-client-common-*.apk \
    /apks/openssh-client-default-*.apk \
    /apks/openssh-server-common-*.apk \
    /apks/openssh-server-*.apk

  cat > /mnt/target/usr/local/bin/bc-auth-keys <<'AK_EOF'
#!/bin/sh
SSH_AUTH_SOCK=/run/bloodcrate-ssh-agent.sock exec /usr/bin/ssh-add -L 2>/dev/null || true
AK_EOF
  chmod 0755 /mnt/target/usr/local/bin/bc-auth-keys

  mkdir -p /mnt/target/etc/ssh
  cat > /mnt/target/etc/ssh/sshd_config <<'SSHD_EOF'
Port 22
PermitRootLogin prohibit-password
PasswordAuthentication no
PubkeyAuthentication yes
AuthorizedKeysCommand /usr/local/bin/bc-auth-keys
AuthorizedKeysCommandUser root
AllowAgentForwarding yes
AcceptEnv LANG LC_*
Subsystem sftp internal-sftp
SSHD_EOF
  # Unlock root account for public-key auth without setting any password.
  sed -i 's/^root:!:/root:*:/' /mnt/target/etc/shadow 2>/dev/null || true
fi

cat > /mnt/target/etc/profile.d/bloodcrate.sh <<'PROF_EOF'
export SSH_AUTH_SOCK="/run/bloodcrate-ssh-agent.sock"
if [ -r /run/bloodcrate-tz ]; then
  TZ="\$(cat /run/bloodcrate-tz 2>/dev/null || true)"
  [ -n "\$TZ" ] && export TZ
fi
PROF_EOF

cat > /mnt/target/etc/hosts <<'HOSTS_EOF'
127.0.0.1 localhost
::1       localhost ip6-localhost ip6-loopback
HOSTS_EOF

if [ ! -f /mnt/target/etc/resolv.conf ] || [ ! -s /mnt/target/etc/resolv.conf ]; then
  printf 'nameserver 1.1.1.1\nnameserver 8.8.8.8\n' > /mnt/target/etc/resolv.conf
fi

sync
umount /mnt/target
sync
echo "[bootstrap-$DISTRO] ext4 base image complete"
EOF
chmod 0755 "$BOOTROOT/bootstrap.sh"

dd if=/dev/zero of="$TMP_IMG" bs=1048576 count=0 seek=$((DISK_GIB * 1024)) 2>/dev/null

echo "[fetch-distro] assembling ${DISK_GIB} GiB APFS sparse ext4 base image for $DISTRO..."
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
echo "[fetch-distro] assembled $OUT_IMG (logical ${DISK_GIB} GiB, APFS physical ${ALLOC_KB} KiB)"
