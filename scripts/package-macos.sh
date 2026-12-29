#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

CALLER_PWD="$(pwd)"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

abs_from_caller() {
  case "$1" in
    /*) printf '%s\n' "$1" ;;
    *) printf '%s/%s\n' "$CALLER_PWD" "$1" ;;
  esac
}

SKIP_BUILD=0
RUN_SMOKE=1
UNSIGNED_APP_ONLY=0
VERSION="${BLOODCRATE_VERSION:-}"
BUILD_VERSION="${BLOODCRATE_BUILD_VERSION:-}"
OUT_DIR="${BLOODCRATE_DIST_DIR:-$ROOT/dist/release}"
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"

usage() {
  cat <<'EOF'
Usage: scripts/package-macos.sh [options]

Assembles BloodCrate.app (100% MIT OR Apache-2.0, including Liquid Glass
Assets.car, AppIcon.icns, MenuBarTemplate.pdf, static ARM64 guest_init, and
toolchain-free VM bootstrap scripts) and a branded ULFO
BloodCrate-<version>-arm64.dmg with SHA256SUMS.txt.

Options:
  --skip-build          Reuse existing binaries in dist/ instead of rebuilding
  --unsigned-app-only   Assemble verified unsigned BloodCrate.app and exit
  --version <ver>       Override bundle version (default: pkg/core VERSION)
  --build-version <ver> Override CFBundleVersion (default: same as --version)
  --out-dir <dir>       Output directory (default: dist/release)
  --no-smoke            Skip local binary launch and mounted DMG smoke checks
  -h, --help            Show this help

Local Verification Signing (default: ad-hoc):
  For production distribution signing & dual notarization, use the fail-closed
  ephemeral-keychain pipeline: scripts/release/sign-macos.py.
  APPLE_SIGNING_IDENTITY          Optional Developer ID identity for local sign.
  APPLE_NOTARY_KEYCHAIN_PROFILE   Optional local notarytool keychain profile.
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --skip-build) SKIP_BUILD=1; shift ;;
    --unsigned-app-only) UNSIGNED_APP_ONLY=1; shift ;;
    --no-smoke) RUN_SMOKE=0; shift ;;
    --version)
      [ $# -ge 2 ] || { echo "package-macos: --version requires a value" >&2; exit 1; }
      VERSION="$2"; shift 2 ;;
    --build-version)
      [ $# -ge 2 ] || { echo "package-macos: --build-version requires a value" >&2; exit 1; }
      BUILD_VERSION="$2"; shift 2 ;;
    --out-dir)
      [ $# -ge 2 ] || { echo "package-macos: --out-dir requires a value" >&2; exit 1; }
      OUT_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "package-macos: unknown option: $1" >&2; exit 1 ;;
  esac
done

OUT_DIR="$(abs_from_caller "$OUT_DIR")"
CACHE_ROOT="$(abs_from_caller "$CACHE_ROOT")"
cd "$ROOT"

if [ "$(uname -s)" != "Darwin" ] || [ "$(uname -m)" != "arm64" ]; then
  echo "package-macos: Apple Silicon macOS (Darwin arm64) is required." >&2
  exit 1
fi

if [ -z "$VERSION" ]; then
  VERSION="$(sed -nE 's/^pub const VERSION: str = "([^"]+)"/\1/p' "$ROOT/pkg/core/src/core.blood" | head -n 1)"
fi
if [ -z "$VERSION" ]; then
  echo "package-macos: could not determine VERSION from pkg/core/src/core.blood" >&2
  exit 1
fi
if [ -z "$BUILD_VERSION" ]; then
  BUILD_VERSION="$VERSION"
fi
if ! [[ "$VERSION" =~ ^[0-9A-Za-z._+-]+$ ]] || ! [[ "$BUILD_VERSION" =~ ^[0-9A-Za-z._+-]+$ ]]; then
  echo "package-macos: invalid version string (allowed: [0-9A-Za-z._+-]): version='$VERSION' build='$BUILD_VERSION'" >&2
  exit 1
fi

SIGN_IDENTITY="${APPLE_SIGNING_IDENTITY:-}"
SIGN_MODE="ad-hoc"
if [ -n "$SIGN_IDENTITY" ]; then
  SIGN_MODE="developer-id"
fi

WORK_TMP="$(mktemp -d "${TMPDIR:-/tmp}/bloodcrate-pkg.XXXXXX")"
DMG_MOUNT=""

cleanup() {
  if [ -n "$DMG_MOUNT" ] && [ -d "$DMG_MOUNT" ]; then
    hdiutil detach "$DMG_MOUNT" -quiet >/dev/null 2>&1 || hdiutil detach "$DMG_MOUNT" -force -quiet >/dev/null 2>&1 || true
  fi
  rm -rf "$WORK_TMP"
}
trap cleanup EXIT

echo "==> [Package 1/6] Building release Apple Silicon host binaries & static ARM64 guest_init (version=${VERSION})"
mkdir -p "$ROOT/dist" "$OUT_DIR"
if [ "$SKIP_BUILD" = "0" ]; then
  blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o "$ROOT/dist/bloodcrate-vmm"
  blood build --release --opt 3 --lto thin bloodcrate_daemon.main -o "$ROOT/dist/bloodcrate-daemon"
  blood build --release --opt 3 --lto thin bloodcrate_cli.main -o "$ROOT/dist/bcrate"
  ln -sf bcrate "$ROOT/dist/bcr"
  blood build --release --opt 3 --lto thin bloodcrate_gui.main -o "$ROOT/dist/bloodcrate-gui"

  "$ROOT/scripts/vm/setup-musl-sysroot.sh"
  SYSROOT="${BLOOD_MUSL_SYSROOT:-$CACHE_ROOT/sysroot/aarch64-linux-musl}"
  BLOOD_MUSL_SYSROOT="$SYSROOT" blood build --release --opt z --lto thin \
    bloodcrate_guest_init.main \
    --target aarch64-unknown-linux-musl \
    -o "$ROOT/dist/guest_init"
elif [ ! -f "$ROOT/dist/guest_init" ] && [ -f "$CACHE_ROOT/guest/guest_init" ]; then
  cp "$CACHE_ROOT/guest/guest_init" "$ROOT/dist/guest_init"
fi

for bin in bloodcrate-vmm bloodcrate-daemon bcrate bloodcrate-gui; do
  if [ ! -x "$ROOT/dist/$bin" ]; then
    echo "package-macos: missing release binary: $ROOT/dist/$bin" >&2
    exit 1
  fi
done
if [ ! -f "$ROOT/dist/guest_init" ]; then
  echo "package-macos: missing static ARM64 guest_init: $ROOT/dist/guest_init" >&2
  exit 1
fi
for asset in Assets.car AppIcon.icns MenuBarTemplate.pdf dmg-background.tiff; do
  if [ ! -s "$ROOT/packaging/macos/$asset" ]; then
    echo "package-macos: missing macOS asset packaging/macos/$asset (run python3 scripts/release/generate-assets.py)" >&2
    exit 1
  fi
done

echo "==> [Package 2/6] Verifying Mach-O isolation linkage & static ARM64 ELF guest_init"
for bin in bloodcrate-vmm bloodcrate-daemon bcrate bloodcrate-gui; do
  finfo="$(file "$ROOT/dist/$bin")"
  if ! grep -q "arm64" <<<"$finfo"; then
    echo "package-macos: $bin is not arm64 Mach-O" >&2
    exit 1
  fi
done
guest_info="$(file "$ROOT/dist/guest_init")"
if ! grep -q "ARM aarch64.*statically linked" <<<"$guest_info"; then
  echo "package-macos: guest_init is not static aarch64 ELF: $guest_info" >&2
  exit 1
fi

vmm_libs="$(otool -L "$ROOT/dist/bloodcrate-vmm")"
if ! grep -q "Virtualization.framework" <<<"$vmm_libs"; then
  echo "package-macos: bloodcrate-vmm must link Virtualization.framework" >&2
  exit 1
fi
for forbidden_fw in AppKit.framework Metal.framework QuartzCore.framework CoreGraphics.framework; do
  if grep -q "$forbidden_fw" <<<"$vmm_libs"; then
    echo "package-macos: bloodcrate-vmm violates isolation by linking $forbidden_fw" >&2
    exit 1
  fi
done
for helper in bloodcrate-daemon bcrate; do
  h_libs="$(otool -L "$ROOT/dist/$helper")"
  for forbidden_fw in Virtualization.framework AppKit.framework Metal.framework; do
    if grep -q "$forbidden_fw" <<<"$h_libs"; then
      echo "package-macos: $helper violates isolation by linking $forbidden_fw" >&2
      exit 1
    fi
  done
done

echo "==> [Package 3/6] Assembling MIT/Apache-2.0 BloodCrate.app bundle"
APP_DIR="$OUT_DIR/BloodCrate.app"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources/guest" "$APP_DIR/Contents/Resources/scripts/vm"

sed \
  -e "s/__VERSION__/${VERSION}/g" \
  -e "s/__BUILD_VERSION__/${BUILD_VERSION}/g" \
  "$ROOT/packaging/macos/Info.plist.in" > "$APP_DIR/Contents/Info.plist"
plutil -lint "$APP_DIR/Contents/Info.plist" >/dev/null
PLIST_MINOS="$(plutil -extract LSMinimumSystemVersion raw "$APP_DIR/Contents/Info.plist")"
python3 - "$PLIST_MINOS" "$ROOT/dist/bloodcrate-gui" "$ROOT/dist/bloodcrate-daemon" "$ROOT/dist/bloodcrate-vmm" "$ROOT/dist/bcrate" <<'PY'
import re, subprocess, sys
def parse_ver(s: str) -> tuple[int, ...]:
    return tuple(int(p) for p in s.strip().split("."))
plist_minos = parse_ver(sys.argv[1])
for bpath in sys.argv[2:]:
    out = subprocess.check_output(["otool", "-l", bpath], text=True)
    m = re.search(r"cmd LC_BUILD_VERSION[\s\S]*?\bminos\s+([0-9]+(?:\.[0-9]+)*)", out)
    if not m:
        sys.exit(f"package-macos: missing LC_BUILD_VERSION minos on {bpath}")
    bin_minos = parse_ver(m.group(1))
    if bin_minos > plist_minos:
        sys.exit(f"package-macos: {bpath} minos {m.group(1)} exceeds Info.plist LSMinimumSystemVersion {sys.argv[1]}")
PY
printf 'APPL????' > "$APP_DIR/Contents/PkgInfo"

install -m 755 "$ROOT/dist/bloodcrate-gui" "$APP_DIR/Contents/MacOS/bloodcrate-gui"
install -m 755 "$ROOT/dist/bloodcrate-daemon" "$APP_DIR/Contents/MacOS/bloodcrate-daemon"
install -m 755 "$ROOT/dist/bloodcrate-vmm" "$APP_DIR/Contents/MacOS/bloodcrate-vmm"
install -m 755 "$ROOT/dist/bcrate" "$APP_DIR/Contents/MacOS/bcrate"
ln -sf bcrate "$APP_DIR/Contents/MacOS/bcr"

# Restore local ad-hoc virtualization entitlement on dist/bloodcrate-vmm after copying
# the unsigned binary into BloodCrate.app so local ./dist/bcrate start keeps working.
if [ "$SKIP_BUILD" = "0" ]; then
  "$ROOT/scripts/codesign-vmm.sh" "$ROOT/dist/bloodcrate-vmm" >/dev/null
fi

install -m 644 "$ROOT/packaging/macos/Assets.car" "$APP_DIR/Contents/Resources/Assets.car"
install -m 644 "$ROOT/packaging/macos/AppIcon.icns" "$APP_DIR/Contents/Resources/AppIcon.icns"
install -m 644 "$ROOT/packaging/macos/MenuBarTemplate.pdf" "$APP_DIR/Contents/Resources/MenuBarTemplate.pdf"
install -m 644 "$ROOT/LICENSE-MIT" "$APP_DIR/Contents/Resources/LICENSE-MIT"
install -m 644 "$ROOT/LICENSE-APACHE" "$APP_DIR/Contents/Resources/LICENSE-APACHE"
install -m 755 "$ROOT/dist/guest_init" "$APP_DIR/Contents/Resources/guest/guest_init"
install -m 755 "$ROOT/scripts/vm/fetch-kernel.sh" "$APP_DIR/Contents/Resources/scripts/vm/fetch-kernel.sh"
install -m 755 "$ROOT/scripts/vm/pack-initramfs.sh" "$APP_DIR/Contents/Resources/scripts/vm/pack-initramfs.sh"
install -m 755 "$ROOT/scripts/vm/build-rootfs.sh" "$APP_DIR/Contents/Resources/scripts/vm/build-rootfs.sh"
install -m 755 "$ROOT/scripts/vm/fetch-distro-rootfs.sh" "$APP_DIR/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh"

# Enforce zero GPL kernel binaries/modules inside BloodCrate.app.
if [ -n "$(find "$APP_DIR" \( -name '*.ko' -o -name '*.ko.gz' -o -name 'Image' -o -name 'vmlinuz*' \))" ]; then
  echo "package-macos: GPL kernel binary/module forbidden inside BloodCrate.app" >&2
  exit 1
fi

if [ "$UNSIGNED_APP_ONLY" = "1" ]; then
  echo "BloodCrate unsigned bundle assembled: $APP_DIR"
  exit 0
fi

echo "==> [Package 4/6] Codesigning inside-out (mode=${SIGN_MODE}, Hardened Runtime + scoped VMM entitlement)"
VMM_ENT="$ROOT/entitlements/vmm.entitlements"
if [ "$SIGN_MODE" = "developer-id" ]; then
  SIGN_ARGS=(--force --options runtime --timestamp --sign "$SIGN_IDENTITY")
else
  SIGN_ARGS=(--force --options runtime --sign -)
fi

codesign "${SIGN_ARGS[@]}" --entitlements "$VMM_ENT" "$APP_DIR/Contents/MacOS/bloodcrate-vmm"
codesign "${SIGN_ARGS[@]}" "$APP_DIR/Contents/MacOS/bloodcrate-daemon"
codesign "${SIGN_ARGS[@]}" "$APP_DIR/Contents/MacOS/bcrate"
codesign "${SIGN_ARGS[@]}" "$APP_DIR"

codesign --verify --deep --strict --verbose=2 "$APP_DIR"

vmm_ent_out="$(codesign -d --entitlements - --xml "$APP_DIR/Contents/MacOS/bloodcrate-vmm" 2>/dev/null || true)"
if ! grep -q "com.apple.security.virtualization" <<<"$vmm_ent_out"; then
  echo "package-macos: missing com.apple.security.virtualization on bundled bloodcrate-vmm" >&2
  exit 1
fi
for unpriv in bloodcrate-daemon bcrate bloodcrate-gui; do
  unpriv_ent="$(codesign -d --entitlements - --xml "$APP_DIR/Contents/MacOS/$unpriv" 2>/dev/null || true)"
  if [ -n "$unpriv_ent" ]; then
    echo "package-macos: unexpected entitlement on $unpriv" >&2
    exit 1
  fi
done
for bin in bloodcrate-vmm bloodcrate-daemon bcrate bloodcrate-gui; do
  cs_info="$(codesign -dvv "$APP_DIR/Contents/MacOS/$bin" 2>&1)"
  if ! grep -q "flags=.*runtime" <<<"$cs_info"; then
    echo "package-macos: Hardened Runtime flag missing on $bin" >&2
    exit 1
  fi
done

NOTARY_ARGS=()
if [ "$SIGN_MODE" = "developer-id" ]; then
  if [ -n "${APPLE_NOTARY_KEYCHAIN_PROFILE:-}" ]; then
    NOTARY_ARGS=(--keychain-profile "$APPLE_NOTARY_KEYCHAIN_PROFILE")
  elif [ -n "${APPLE_API_KEY:-}" ] && [ -n "${APPLE_API_KEY_ID:-}" ] && [ -n "${APPLE_API_ISSUER:-}" ]; then
    NOTARY_ARGS=(--key "$APPLE_API_KEY" --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER")
  fi
fi

NOTARIZED=0
if [ "$SIGN_MODE" = "developer-id" ] && [ "${#NOTARY_ARGS[@]}" -gt 0 ]; then
  echo "  [notarytool] notarizing and stapling BloodCrate.app before DMG assembly..."
  APP_ZIP="$WORK_TMP/BloodCrate-${VERSION}-arm64-app.zip"
  ditto -c -k --keepParent "$APP_DIR" "$APP_ZIP"
  xcrun notarytool submit "$APP_ZIP" "${NOTARY_ARGS[@]}" --wait
  xcrun stapler staple "$APP_DIR"
  xcrun stapler validate "$APP_DIR"
  spctl --assess --type execute --verbose=4 "$APP_DIR"
elif [ "$SIGN_MODE" = "developer-id" ]; then
  echo "  [notarytool] Developer ID signed; skipped local notarization (use scripts/release/sign-macos.py for release builds)"
else
  echo "  [spctl] informational Gatekeeper check (ad-hoc signature expected to report unnotarized):"
  spctl --assess --type execute --verbose=4 "$APP_DIR" 2>&1 || true
fi

echo "==> [Package 5/6] Building branded ULFO DMG and SHA-256 manifest"
DMG_NAME="BloodCrate-${VERSION}-arm64.dmg"
DMG_PATH="$OUT_DIR/$DMG_NAME"

DMG_PY="${BLOODCRATE_DMG_PYTHON:-}"
if [ -z "$DMG_PY" ] && [ -x "$CACHE_ROOT/dmg-venv/bin/python" ]; then
  DMG_PY="$CACHE_ROOT/dmg-venv/bin/python"
elif [ -z "$DMG_PY" ]; then
  DMG_PY="python3"
fi

DMG_FLAGS=(
  --app "$APP_DIR"
  --output "$DMG_PATH"
  --volname "BloodCrate"
  --icon "$ROOT/packaging/macos/AppIcon.icns"
  --background "$ROOT/packaging/macos/dmg-background.tiff"
)
if [ "$SIGN_MODE" != "developer-id" ] && ! "$DMG_PY" -c "import ds_store, mac_alias" >/dev/null 2>&1; then
  DMG_FLAGS+=(--allow-no-ds-store)
fi
"$DMG_PY" "$ROOT/scripts/release/build-dmg.py" "${DMG_FLAGS[@]}"

if [ "$SIGN_MODE" = "developer-id" ]; then
  codesign --force --timestamp --sign "$SIGN_IDENTITY" "$DMG_PATH"
  codesign --verify --strict --verbose=2 "$DMG_PATH"
  if [ "${#NOTARY_ARGS[@]}" -gt 0 ]; then
    echo "  [notarytool] submitting $DMG_NAME and waiting for Apple notarization..."
    xcrun notarytool submit "$DMG_PATH" "${NOTARY_ARGS[@]}" --wait
    xcrun stapler staple "$DMG_PATH"
    xcrun stapler validate "$DMG_PATH"
    spctl --assess --type open --context context:primary-signature --verbose=4 "$DMG_PATH"
    NOTARIZED=1
  fi
fi

(
  cd "$OUT_DIR"
  shasum -a 256 "$DMG_NAME" > SHA256SUMS.txt
)

if [ "$RUN_SMOKE" = "1" ]; then
  echo "==> [Package 6/6] Running bundle, mounted ULFO DMG & zero-toolchain initramfs smoke checks"
  "$APP_DIR/Contents/MacOS/bcrate" version >/dev/null
  "$APP_DIR/Contents/MacOS/bcr" --help >/dev/null
  "$APP_DIR/Contents/MacOS/bloodcrate-daemon" --help >/dev/null
  "$APP_DIR/Contents/MacOS/bloodcrate-vmm" --help >/dev/null
  "$APP_DIR/Contents/MacOS/bloodcrate-gui" --help >/dev/null
  "$APP_DIR/Contents/MacOS/bloodcrate-gui" --data-dir "$WORK_TMP/gui-smoke" --no-menubar --smoke-ms 700 --theme dark >/dev/null

  DMG_MOUNT="$WORK_TMP/dmg-mnt"
  mkdir -p "$DMG_MOUNT"
  hdiutil attach "$DMG_PATH" -mountpoint "$DMG_MOUNT" -nobrowse -readonly -quiet
  test -L "$DMG_MOUNT/Applications"
  test -f "$DMG_MOUNT/.VolumeIcon.icns"
  test -f "$DMG_MOUNT/.background/dmg-background.tiff"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bloodcrate-gui"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bloodcrate-vmm"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bloodcrate-daemon"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bcrate"
  test -L "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bcr"
  test -s "$DMG_MOUNT/BloodCrate.app/Contents/Resources/Assets.car"
  test -s "$DMG_MOUNT/BloodCrate.app/Contents/Resources/AppIcon.icns"
  test -s "$DMG_MOUNT/BloodCrate.app/Contents/Resources/MenuBarTemplate.pdf"
  icon_name="$(plutil -extract CFBundleIconName raw "$DMG_MOUNT/BloodCrate.app/Contents/Info.plist")"
  test "$icon_name" = "AppIcon"
  test -f "$DMG_MOUNT/BloodCrate.app/Contents/Resources/guest/guest_init"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-kernel.sh"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/pack-initramfs.sh"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/build-rootfs.sh"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh"
  codesign --verify --deep --strict "$DMG_MOUNT/BloodCrate.app"
  "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bcrate" version >/dev/null

  # Verify bundled pack-initramfs.sh packs initramfs from read-only DMG under minimal Finder PATH when kernel modules are cached.
  if [ -d "$CACHE_ROOT/kernel/modules" ] && [ -f "$CACHE_ROOT/kernel/Image" ]; then
    PACK_CACHE="$WORK_TMP/pack-cache"
    mkdir -p "$PACK_CACHE/kernel"
    cp -R "$CACHE_ROOT/kernel/modules" "$PACK_CACHE/kernel/modules"
    cp "$CACHE_ROOT/kernel/Image" "$PACK_CACHE/kernel/Image"
    PATH="/usr/bin:/bin:/usr/sbin:/sbin" BLOODCRATE_CACHE_DIR="$PACK_CACHE" \
      "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/pack-initramfs.sh" >/dev/null
    test -s "$PACK_CACHE/guest/initramfs.cpio.gz"
  fi

  # Verify symlinked scripts fail closed before network I/O on invalid explicit overrides.
  ln -sf "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh" "$WORK_TMP/fetch-distro-link"
  ln -sf "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/build-rootfs.sh" "$WORK_TMP/build-rootfs-link"
  if PATH="/usr/bin:/bin:/usr/sbin:/sbin" BLOODCRATE_VMM_BIN="/tmp" "$WORK_TMP/fetch-distro-link" alpine "$WORK_TMP/x.raw" >/dev/null 2>&1; then
    echo "package-macos: expected symlinked fetch-distro-rootfs.sh to reject directory BLOODCRATE_VMM_BIN" >&2
    exit 1
  fi
  if PATH="/usr/bin:/bin:/usr/sbin:/sbin" BLOODCRATE_INITRD="$WORK_TMP/missing.cpio.gz" "$WORK_TMP/build-rootfs-link" "$WORK_TMP/r.raw" >/dev/null 2>&1; then
    echo "package-macos: expected symlinked build-rootfs.sh to reject missing BLOODCRATE_INITRD" >&2
    exit 1
  fi

  hdiutil detach "$DMG_MOUNT" -quiet
  DMG_MOUNT=""
else
  echo "==> [Package 6/6] Skipped smoke checks (--no-smoke)"
fi

DMG_SHA="$(awk '{print $1}' "$OUT_DIR/SHA256SUMS.txt")"
DMG_SIZE="$(stat -f '%z' "$DMG_PATH")"
echo "BloodCrate macOS package verified:"
echo "  app:       $APP_DIR"
echo "  dmg:       $DMG_PATH ($DMG_SIZE bytes)"
echo "  sha256:    $DMG_SHA"
echo "  signing:   $SIGN_MODE (notarized=$NOTARIZED)"
