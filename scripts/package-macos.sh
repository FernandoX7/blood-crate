#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

SKIP_BUILD=0
RUN_SMOKE=1
VERSION="${BLOODCRATE_VERSION:-}"
BUILD_VERSION="${BLOODCRATE_BUILD_VERSION:-}"
OUT_DIR="${BLOODCRATE_DIST_DIR:-$ROOT/dist/release}"

usage() {
  cat <<'EOF'
Usage: scripts/package-macos.sh [options]

Assembles BloodCrate.app and BloodCrate-<version>-arm64.dmg with strict
process-level entitlements and SHA256SUMS.txt.

Options:
  --skip-build          Reuse existing binaries in dist/ instead of rebuilding
  --version <ver>       Override bundle version (default: pkg/core VERSION)
  --build-version <ver> Override CFBundleVersion (default: same as --version)
  --out-dir <dir>       Output directory (default: dist/release)
  --no-smoke            Skip local binary launch and mounted DMG smoke checks
  -h, --help            Show this help

Signing & Notarization Environment Variables (never hardcoded):
  APPLE_SIGNING_IDENTITY          Developer ID Application identity. When unset,
                                  signs ad-hoc (-) for local verification.
  APPLE_NOTARY_KEYCHAIN_PROFILE   notarytool keychain profile name, OR:
  APPLE_API_KEY                   Path to App Store Connect .p8 key file
  APPLE_API_KEY_ID                App Store Connect API Key ID
  APPLE_API_ISSUER                App Store Connect Issuer UUID, OR:
  APPLE_ID / APPLE_TEAM_ID / APPLE_APP_PASSWORD
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --skip-build) SKIP_BUILD=1; shift ;;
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

echo "==> [Package 1/6] Building release Apple Silicon binaries (version=${VERSION}, signing=${SIGN_MODE})"
mkdir -p "$ROOT/dist" "$OUT_DIR"
if [ "$SKIP_BUILD" = "0" ]; then
  blood build --release --opt 3 bloodcrate_vmm.main -o "$ROOT/dist/bloodcrate-vmm"
  blood build --release --opt 3 bloodcrate_daemon.main -o "$ROOT/dist/bloodcrate-daemon"
  blood build --release --opt 3 bloodcrate_cli.main -o "$ROOT/dist/bcrate"
  ln -sf bcrate "$ROOT/dist/bcr"
  blood build --release --opt 3 bloodcrate_gui.main -o "$ROOT/dist/bloodcrate-gui"
fi

for bin in bloodcrate-vmm bloodcrate-daemon bcrate bloodcrate-gui; do
  if [ ! -x "$ROOT/dist/$bin" ]; then
    echo "package-macos: missing release binary: $ROOT/dist/$bin" >&2
    exit 1
  fi
done

echo "==> [Package 2/6] Verifying Mach-O architecture and process-isolation linkage"
for bin in bloodcrate-vmm bloodcrate-daemon bcrate bloodcrate-gui; do
  finfo="$(file "$ROOT/dist/$bin")"
  if ! grep -q "arm64" <<<"$finfo"; then
    echo "package-macos: $bin is not arm64 Mach-O" >&2
    exit 1
  fi
done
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

echo "==> [Package 3/6] Assembling BloodCrate.app bundle"
APP_DIR="$OUT_DIR/BloodCrate.app"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources/scripts/vm"

sed \
  -e "s/__VERSION__/${VERSION}/g" \
  -e "s/__BUILD_VERSION__/${BUILD_VERSION}/g" \
  "$ROOT/packaging/macos/Info.plist.in" > "$APP_DIR/Contents/Info.plist"
plutil -lint "$APP_DIR/Contents/Info.plist" >/dev/null
printf 'APPL????' > "$APP_DIR/Contents/PkgInfo"

install -m 755 "$ROOT/dist/bloodcrate-gui" "$APP_DIR/Contents/MacOS/bloodcrate-gui"
install -m 755 "$ROOT/dist/bloodcrate-daemon" "$APP_DIR/Contents/MacOS/bloodcrate-daemon"
install -m 755 "$ROOT/dist/bloodcrate-vmm" "$APP_DIR/Contents/MacOS/bloodcrate-vmm"
install -m 755 "$ROOT/dist/bcrate" "$APP_DIR/Contents/MacOS/bcrate"
ln -sf bcrate "$APP_DIR/Contents/MacOS/bcr"

install -m 644 "$ROOT/LICENSE-MIT" "$APP_DIR/Contents/Resources/LICENSE-MIT"
install -m 644 "$ROOT/LICENSE-APACHE" "$APP_DIR/Contents/Resources/LICENSE-APACHE"
install -m 755 "$ROOT/scripts/vm/fetch-distro-rootfs.sh" "$APP_DIR/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh"
install -m 755 "$ROOT/scripts/vm/fetch-kernel.sh" "$APP_DIR/Contents/Resources/scripts/vm/fetch-kernel.sh"

echo "==> [Package 4/6] Codesigning inside-out (mode=${SIGN_MODE}, Hardened Runtime + scoped VMM entitlement)"
VMM_ENT="$ROOT/entitlements/vmm.entitlements"
if [ "$SIGN_MODE" = "developer-id" ]; then
  SIGN_ARGS=(--force --options runtime --timestamp --sign "$SIGN_IDENTITY")
else
  SIGN_ARGS=(--force --options runtime --sign -)
fi

# Sign nested helper Mach-O binaries first; only bloodcrate-vmm receives virtualization entitlement.
codesign "${SIGN_ARGS[@]}" --entitlements "$VMM_ENT" "$APP_DIR/Contents/MacOS/bloodcrate-vmm"
codesign "${SIGN_ARGS[@]}" "$APP_DIR/Contents/MacOS/bloodcrate-daemon"
codesign "${SIGN_ARGS[@]}" "$APP_DIR/Contents/MacOS/bcrate"
# Sign the bundle last (signs CFBundleExecutable bloodcrate-gui and seals CodeResources).
codesign "${SIGN_ARGS[@]}" "$APP_DIR"

codesign --verify --deep --strict --verbose=2 "$APP_DIR"

vmm_ent_out="$(codesign -d --entitlements :- "$APP_DIR/Contents/MacOS/bloodcrate-vmm" 2>/dev/null || true)"
if ! grep -q "com.apple.security.virtualization" <<<"$vmm_ent_out"; then
  echo "package-macos: missing com.apple.security.virtualization on bundled bloodcrate-vmm" >&2
  exit 1
fi
for unpriv in bloodcrate-daemon bcrate bloodcrate-gui; do
  unpriv_ent="$(codesign -d --entitlements :- "$APP_DIR/Contents/MacOS/$unpriv" 2>/dev/null || true)"
  if grep -q "com.apple.security.virtualization" <<<"$unpriv_ent"; then
    echo "package-macos: unexpected virtualization entitlement on $unpriv" >&2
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
  elif [ -n "${APPLE_ID:-}" ] && [ -n "${APPLE_TEAM_ID:-}" ] && [ -n "${APPLE_APP_PASSWORD:-}" ]; then
    NOTARY_ARGS=(--apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_PASSWORD")
  fi
fi

NOTARIZED=0
if [ "$SIGN_MODE" = "developer-id" ] && [ "${#NOTARY_ARGS[@]}" -gt 0 ]; then
  echo "  [notarytool] notarizing and stapling BloodCrate.app before DMG assembly (offline ticket inside DMG)..."
  APP_ZIP="$WORK_TMP/BloodCrate-${VERSION}-arm64-app.zip"
  ditto -c -k --keepParent "$APP_DIR" "$APP_ZIP"
  xcrun notarytool submit "$APP_ZIP" "${NOTARY_ARGS[@]}" --wait
  xcrun stapler staple "$APP_DIR"
  xcrun stapler validate "$APP_DIR"
  spctl --assess --type execute --verbose=4 "$APP_DIR"
elif [ "$SIGN_MODE" = "developer-id" ]; then
  echo "  [notarytool] Developer ID signed; skipped notarization and Gatekeeper enforcement because no APPLE_NOTARY_* credentials were set"
else
  echo "  [spctl] informational Gatekeeper check (ad-hoc signature expected to report unnotarized):"
  spctl --assess --type execute --verbose=4 "$APP_DIR" 2>&1 || true
fi

echo "==> [Package 5/6] Building compressed DMG and SHA-256 manifest"
DMG_NAME="BloodCrate-${VERSION}-arm64.dmg"
DMG_PATH="$OUT_DIR/$DMG_NAME"
DMG_STAGE="$WORK_TMP/dmg-stage"
mkdir -p "$DMG_STAGE"
ditto "$APP_DIR" "$DMG_STAGE/BloodCrate.app"
ln -s /Applications "$DMG_STAGE/Applications"

rm -f "$DMG_PATH"
hdiutil create \
  -volname "BloodCrate" \
  -srcfolder "$DMG_STAGE" \
  -ov \
  -format UDZO \
  -imagekey zlib-level=9 \
  "$DMG_PATH" >/dev/null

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
  echo "==> [Package 6/6] Running end-to-end bundle & mounted DMG smoke verification"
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
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bloodcrate-gui"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bloodcrate-vmm"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bloodcrate-daemon"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bcrate"
  test -L "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bcr"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh"
  test -x "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-kernel.sh"
  codesign --verify --deep --strict "$DMG_MOUNT/BloodCrate.app"
  "$DMG_MOUNT/BloodCrate.app/Contents/MacOS/bcrate" version >/dev/null
  FETCH_SMOKE_ERR=""
  if FETCH_SMOKE_ERR="$(PATH="/usr/bin:/bin:/usr/sbin:/sbin" BLOODCRATE_CACHE_DIR="$WORK_TMP/empty-cache" "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh" alpine "$WORK_TMP/smoke-alpine.raw" 2>&1)"; then
    echo "package-macos: expected bundled fetch-distro-rootfs.sh to fail cleanly when initramfs is missing" >&2
    exit 1
  fi
  if ! grep -q "missing guest initramfs" <<<"$FETCH_SMOKE_ERR"; then
    echo "package-macos: unexpected bundled fetch-distro-rootfs.sh error: $FETCH_SMOKE_ERR" >&2
    exit 1
  fi
  ln -sf "$DMG_MOUNT/BloodCrate.app/Contents/Resources/scripts/vm/fetch-distro-rootfs.sh" "$WORK_TMP/fetch-distro-link"
  FETCH_LINK_ERR=""
  if FETCH_LINK_ERR="$(PATH="/usr/bin:/bin:/usr/sbin:/sbin" BLOODCRATE_CACHE_DIR="$WORK_TMP/empty-cache" "$WORK_TMP/fetch-distro-link" alpine "$WORK_TMP/smoke-alpine.raw" 2>&1)"; then
    echo "package-macos: expected symlinked fetch-distro-rootfs.sh to fail cleanly when initramfs is missing" >&2
    exit 1
  fi
  if ! grep -q "missing guest initramfs" <<<"$FETCH_LINK_ERR"; then
    echo "package-macos: unexpected symlinked fetch-distro-rootfs.sh error: $FETCH_LINK_ERR" >&2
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
