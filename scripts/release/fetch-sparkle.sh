#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Fetches, SHA-256-verifies, and extracts pinned Sparkle 2.10.1 (MIT License) into
# ${BLOODCRATE_CACHE_DIR:-$HOME/.cache/bloodcrate}/sparkle/2.10.1/.
# Never commits third-party binaries or frameworks to Git.

CALLER_PWD="$(pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

abs_from_caller() {
  case "$1" in
    /*) printf '%s\n' "$1" ;;
    *) printf '%s/%s\n' "$CALLER_PWD" "$1" ;;
  esac
}

SPARKLE_VERSION="2.10.1"
SPARKLE_ARCHIVE_NAME="Sparkle-2.10.1.tar.xz"
SPARKLE_ARCHIVE_URL="https://github.com/sparkle-project/Sparkle/releases/download/2.10.1/Sparkle-2.10.1.tar.xz"
SPARKLE_ARCHIVE_BYTES="16346336"
SPARKLE_ARCHIVE_SHA256="1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27"
SPARKLE_LICENSE_SHA256="389a4e4e9a32f059775b13a06e25a591445ba229d2838d26dd3e7c0c45127cfe"

CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
CONFIG_PATH="$ROOT/scripts/release/updater-config.json"
CONFIG_EXPLICIT=0
OFFLINE="${BLOOD_OFFLINE:-0}"
PRINT_DIR=0

usage() {
  cat <<'EOF'
Usage: scripts/release/fetch-sparkle.sh [options]

Downloads (or verifies cached) Sparkle 2.10.1 archive with exact byte-size,
SHA-256, and MIT LICENSE SHA-256 verification.

Options:
  --cache-dir <dir>   Override cache root (default: $BLOODCRATE_CACHE_DIR or ~/.cache/bloodcrate)
  --config <path>     Optional updater-config.json to cross-check pinned Sparkle constants
  --offline           Refuse network downloads; require a valid cached archive
  --print-dir         Print the verified extracted Sparkle directory path on stdout
  -h, --help          Show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --cache-dir)
      [ $# -ge 2 ] || { echo "fetch-sparkle: --cache-dir requires a value" >&2; exit 1; }
      CACHE_ROOT="$2"; shift 2 ;;
    --config)
      [ $# -ge 2 ] || { echo "fetch-sparkle: --config requires a value" >&2; exit 1; }
      CONFIG_PATH="$2"; CONFIG_EXPLICIT=1; shift 2 ;;
    --offline) OFFLINE=1; shift ;;
    --print-dir) PRINT_DIR=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "fetch-sparkle: unknown option: $1" >&2; exit 1 ;;
  esac
done

CACHE_ROOT="$(abs_from_caller "$CACHE_ROOT")"
CONFIG_PATH="$(abs_from_caller "$CONFIG_PATH")"

# When updater-config.json is present, cross-check pinned Sparkle fields fail-closed.
if [ "$CONFIG_EXPLICIT" = "1" ] && [ ! -f "$CONFIG_PATH" ]; then
  echo "fetch-sparkle: explicit --config file not found: $CONFIG_PATH" >&2
  exit 1
fi
if [ -f "$CONFIG_PATH" ]; then
  python3 - "$CONFIG_PATH" "$SPARKLE_VERSION" "$SPARKLE_ARCHIVE_URL" "$SPARKLE_ARCHIVE_BYTES" "$SPARKLE_ARCHIVE_SHA256" "$SPARKLE_LICENSE_SHA256" <<'PY'
import json
import sys
from pathlib import Path

cfg_path = Path(sys.argv[1])
exp_ver, exp_url, exp_bytes_s, exp_sha, exp_lic_sha = sys.argv[2:7]
exp_bytes = int(exp_bytes_s)

def reject_dups(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate JSON key: {k}")
        obj[k] = v
    return obj

data = json.loads(cfg_path.read_text(encoding="utf-8"), object_pairs_hook=reject_dups)
sp = data.get("sparkle", data.get("macos", data))
if not isinstance(sp, dict):
    sys.exit("fetch-sparkle: invalid updater-config.json structure")

checks = [
    ("sparkle_version", exp_ver),
    ("sparkle_archive_url", exp_url),
    ("sparkle_archive_bytes", exp_bytes),
    ("sparkle_archive_sha256", exp_sha),
    ("sparkle_license_sha256", exp_lic_sha),
]
for key, expected in checks:
    val = sp.get(key)
    if val != expected:
        sys.exit(f"fetch-sparkle: updater-config.json {key} mismatch ({val!r} != {expected!r})")
PY
fi

SPARKLE_DIR="$CACHE_ROOT/sparkle/$SPARKLE_VERSION"
ARCHIVE_PATH="$SPARKLE_DIR/$SPARKLE_ARCHIVE_NAME"
EXTRACT_DIR="$SPARKLE_DIR/extracted"
STAMP_FILE="$EXTRACT_DIR/.verified-sha256"

mkdir -p "$SPARKLE_DIR"

verify_archive_file() {
  local path="$1"
  [ -f "$path" ] && [ ! -L "$path" ] || return 1
  local got_bytes got_sha
  got_bytes="$(stat -f '%z' "$path" 2>/dev/null || wc -c < "$path" | tr -d ' ')"
  if [ "$got_bytes" != "$SPARKLE_ARCHIVE_BYTES" ]; then
    echo "fetch-sparkle: byte size mismatch for $path (expected $SPARKLE_ARCHIVE_BYTES, got $got_bytes)" >&2
    return 1
  fi
  got_sha="$(shasum -a 256 "$path" | awk '{print $1}')"
  if [ "$got_sha" != "$SPARKLE_ARCHIVE_SHA256" ]; then
    echo "fetch-sparkle: SHA-256 mismatch for $path (expected $SPARKLE_ARCHIVE_SHA256, got $got_sha)" >&2
    return 1
  fi
  return 0
}

verify_extracted_dir() {
  local dir="$1"
  [ -d "$dir/Sparkle.framework" ] || return 1
  [ -x "$dir/bin/generate_keys" ] || return 1
  [ -x "$dir/bin/sign_update" ] || return 1
  [ -f "$dir/LICENSE" ] || return 1
  local lic_sha
  lic_sha="$(shasum -a 256 "$dir/LICENSE" | awk '{print $1}')"
  if [ "$lic_sha" != "$SPARKLE_LICENSE_SHA256" ]; then
    echo "fetch-sparkle: LICENSE SHA-256 mismatch (expected $SPARKLE_LICENSE_SHA256, got $lic_sha)" >&2
    return 1
  fi
  return 0
}

TMP_DL=""
TMP_EX=""
cleanup() {
  if [ -n "$TMP_DL" ]; then
    rm -f "$TMP_DL"
  fi
  if [ -n "$TMP_EX" ]; then
    rm -rf "$TMP_EX"
  fi
}
trap cleanup EXIT

if ! verify_archive_file "$ARCHIVE_PATH" 2>/dev/null; then
  if [ "$OFFLINE" = "1" ]; then
    echo "fetch-sparkle: offline mode enabled and verified archive not found at $ARCHIVE_PATH" >&2
    exit 1
  fi
  rm -f "$ARCHIVE_PATH"
  TMP_DL="${ARCHIVE_PATH}.tmp.$$"
  if [ "$PRINT_DIR" = "0" ]; then
    echo "[fetch-sparkle] downloading $SPARKLE_ARCHIVE_NAME ($SPARKLE_ARCHIVE_BYTES bytes)"
  fi
  curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -o "$TMP_DL" "$SPARKLE_ARCHIVE_URL"
  if ! verify_archive_file "$TMP_DL"; then
    rm -f "$TMP_DL"
    exit 1
  fi
  chmod 644 "$TMP_DL"
  mv "$TMP_DL" "$ARCHIVE_PATH"
  TMP_DL=""
fi

need_extract=0
if [ ! -f "$STAMP_FILE" ] || [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" != "$SPARKLE_ARCHIVE_SHA256" ]; then
  need_extract=1
elif ! verify_extracted_dir "$EXTRACT_DIR" 2>/dev/null; then
  need_extract=1
fi

if [ "$need_extract" = "1" ]; then
  TMP_EX="$(mktemp -d "$SPARKLE_DIR/.extract.XXXXXX")"
  tar -xJf "$ARCHIVE_PATH" -C "$TMP_EX"
  if ! verify_extracted_dir "$TMP_EX"; then
    echo "fetch-sparkle: extracted Sparkle archive failed integrity/LICENSE verification" >&2
    exit 1
  fi
  printf '%s\n' "$SPARKLE_ARCHIVE_SHA256" > "$TMP_EX/.verified-sha256"
  rm -rf "$EXTRACT_DIR"
  mv "$TMP_EX" "$EXTRACT_DIR"
  TMP_EX=""
fi

if [ "$PRINT_DIR" = "1" ]; then
  printf '%s\n' "$EXTRACT_DIR"
else
  echo "[fetch-sparkle] ready: $EXTRACT_DIR (Sparkle $SPARKLE_VERSION, $SPARKLE_ARCHIVE_BYTES bytes, archive+MIT LICENSE SHA-256 verified)"
fi
