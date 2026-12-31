#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Reproducibly assembles a pinned aarch64-linux-musl sysroot outside the Git workspace.
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
DL_DIR="$CACHE_ROOT/downloads"
SYSROOT="${BLOOD_MUSL_SYSROOT:-$CACHE_ROOT/sysroot/aarch64-linux-musl}"

BASE_URL="https://dl-cdn.alpinelinux.org/alpine/v3.22/main/aarch64"

MUSL_DEV_PKG="musl-dev-1.2.5-r14.apk"
MUSL_DEV_SHA="05893b5ee0b24b77997a8e57e653d3215b3c466d2fda77dc4f7240dd0b102015"

LINUX_HDR_PKG="linux-headers-6.14.2-r0.apk"
LINUX_HDR_SHA="08bc7264055d4ceca249e21f47875ccd7ae2dc7eaf49e235a83b1059e06d9089"

GCC_PKG="gcc-14.2.0-r6.apk"
GCC_SHA="0224b985a055ef90324dee9a65c5683f28499f0798db23cae90b40ebba620772"
GCC_RT_DIR="usr/lib/gcc/aarch64-alpine-linux-musl/14.2.0"

mkdir -p "$DL_DIR" "$SYSROOT"

fetch_and_verify() {
  local pkg="$1"
  local expected="$2"
  local dst="$DL_DIR/$pkg"
  if [ ! -f "$dst" ]; then
    echo "[musl-sysroot] downloading $pkg"
    curl -fsSL --retry 3 -o "$dst.tmp" "$BASE_URL/$pkg"
    mv "$dst.tmp" "$dst"
  fi
  local got
  got="$(shasum -a 256 "$dst" | awk '{print $1}')"
  if [ "$got" != "$expected" ]; then
    echo "[musl-sysroot] SHA-256 mismatch for $pkg: expected $expected got $got" >&2
    rm -f "$dst"
    exit 1
  fi
}

if [ -f "$SYSROOT/usr/lib/libc.a" ] \
  && [ -f "$SYSROOT/usr/lib/crtbeginT.o" ] \
  && [ -f "$SYSROOT/usr/lib/crtend.o" ] \
  && [ -f "$SYSROOT/usr/lib/libgcc.a" ] \
  && [ -f "$SYSROOT/usr/lib/libgcc_eh.a" ] \
  && [ -f "$SYSROOT/usr/include/linux/vm_sockets.h" ]; then
  echo "[musl-sysroot] ready: $SYSROOT"
  exit 0
fi

fetch_and_verify "$MUSL_DEV_PKG" "$MUSL_DEV_SHA"
fetch_and_verify "$LINUX_HDR_PKG" "$LINUX_HDR_SHA"
fetch_and_verify "$GCC_PKG" "$GCC_SHA"

tar -xzf "$DL_DIR/$MUSL_DEV_PKG" -C "$SYSROOT" usr/ 2>/dev/null || true
tar -xzf "$DL_DIR/$LINUX_HDR_PKG" -C "$SYSROOT" usr/ 2>/dev/null || true

GCC_TMP="$(mktemp -d)"
trap 'rm -rf "$GCC_TMP"' EXIT
tar -xzf "$DL_DIR/$GCC_PKG" -C "$GCC_TMP" \
  "$GCC_RT_DIR/crtbeginT.o" \
  "$GCC_RT_DIR/crtend.o" \
  "$GCC_RT_DIR/libgcc.a" \
  "$GCC_RT_DIR/libgcc_eh.a" 2>/dev/null || true

for f in crtbeginT.o crtend.o libgcc.a libgcc_eh.a; do
  if [ ! -f "$GCC_TMP/$GCC_RT_DIR/$f" ]; then
    echo "[musl-sysroot] missing extracted runtime file: $f" >&2
    exit 1
  fi
  cp "$GCC_TMP/$GCC_RT_DIR/$f" "$SYSROOT/usr/lib/$f"
done

if [ ! -f "$SYSROOT/usr/lib/libc.a" ] || [ ! -f "$SYSROOT/usr/include/linux/vm_sockets.h" ]; then
  echo "[musl-sysroot] incomplete sysroot at $SYSROOT" >&2
  exit 1
fi
echo "[musl-sysroot] assembled and verified: $SYSROOT"
