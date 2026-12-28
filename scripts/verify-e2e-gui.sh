#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

DOCKER_SOCK="$HOME/.bloodcrate/run/docker.sock"
BCRATE="$ROOT/dist/bcrate"
GUI_BIN="$ROOT/dist/bloodcrate-gui"
DAEMON_BIN="$ROOT/dist/bloodcrate-daemon"
TMP_CLIP_DIR=""
CLIP_DAEMON_PID=""

cleanup() {
  if [ -n "$CLIP_DAEMON_PID" ] && kill -0 "$CLIP_DAEMON_PID" 2>/dev/null; then
    kill -TERM "$CLIP_DAEMON_PID" 2>/dev/null || true
    for _ in $(seq 1 30); do
      if ! kill -0 "$CLIP_DAEMON_PID" 2>/dev/null; then
        break
      fi
      sleep 0.1
    done
    kill -9 "$CLIP_DAEMON_PID" 2>/dev/null || true
  fi
  if [ -n "$TMP_CLIP_DIR" ] && [ -d "$TMP_CLIP_DIR" ]; then
    rm -rf "$TMP_CLIP_DIR"
  fi
}
trap cleanup EXIT

echo "==> [E2E-GUI 1/4] Verifying DESIGN.md token sync & en/es UI catalog parity"
python3 "$ROOT/scripts/sync-design-tokens.py" --check
python3 "$ROOT/scripts/audit-l10n.py" --check

echo "==> [E2E-GUI 2/4] Verifying live Metal desktop window + menu bar smoke (en Dark + es Light)"
if [ ! -x "$GUI_BIN" ]; then
  blood build --release --opt 3 bloodcrate_gui.main -o "$GUI_BIN"
fi
LANG=en_US.UTF-8 "$GUI_BIN" --help | grep -q "BloodCrate Desktop"
LANG=es_MX.UTF-8 "$GUI_BIN" --help | grep -q "Escritorio BloodCrate"
LANG=en_US.UTF-8 "$GUI_BIN" --theme dark --smoke-ms 700
LANG=es_MX.UTF-8 "$GUI_BIN" --theme light --smoke-ms 700
echo "    live Metal window + NSStatusItem menu bar smoke passed (en/Dark and es/Light)"

echo "==> [E2E-GUI 3/4] Verifying live daemon clipboard & Rosetta control endpoints"
python3 - "$DOCKER_SOCK" <<'PY'
import json, socket, sys

def unix_req(sock_path, method, target, body=b""):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5.0)
    s.connect(sock_path)
    hdr = (
        f"{method} {target} HTTP/1.1\r\n"
        f"Host: localhost\r\n"
        f"Connection: close\r\n"
        f"Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    ).encode()
    s.sendall(hdr + body)
    raw = bytearray()
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        raw.extend(chunk)
    s.close()
    head, payload = bytes(raw).split(b"\r\n\r\n", 1)
    status = int(head.split(b" ", 2)[1])
    return status, json.loads(payload.decode())

sock = sys.argv[1]
st0, d0 = unix_req(sock, "GET", "/_bloodcrate/status")
assert st0 == 200 and d0["clipboard_enabled"] is True, (st0, d0)

st1, d1 = unix_req(sock, "POST", "/_bloodcrate/clipboard", b'{"enabled":false}')
assert st1 == 200 and d1["clipboard_enabled"] is False, (st1, d1)
st2, d2 = unix_req(sock, "GET", "/_bloodcrate/status")
assert st2 == 200 and d2["clipboard_enabled"] is False, (st2, d2)

st3, d3 = unix_req(sock, "POST", "/_bloodcrate/clipboard", b'{"enabled":true}')
assert st3 == 200 and d3["clipboard_enabled"] is True, (st3, d3)

cur_ros = bool(d0.get("rosetta_enabled", False))
st4, d4 = unix_req(sock, "POST", "/_bloodcrate/rosetta", json.dumps({"enabled": cur_ros, "restart": False}).encode())
assert st4 == 200 and d4["ok"] is True, (st4, d4)
PY
echo "    live /_bloodcrate/clipboard and /_bloodcrate/rosetta toggle endpoints verified"

echo "==> [E2E-GUI 4/4] Verifying isolated non-destructive guest-to-host clipboard round-trip"
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
TMP_CLIP_DIR="$(mktemp -d /tmp/bc-clip-e2e.XXXXXX)"
CLIP_FILE="$TMP_CLIP_DIR/isolated-clipboard.txt"
cp -c "$CACHE_ROOT/rootfs/rootfs.raw" "$TMP_CLIP_DIR/rootfs.raw"
printf 'HOST_TO_GUEST_ISOLATED_OK' > "$CLIP_FILE"
"$DAEMON_BIN" --data-dir "$TMP_CLIP_DIR/rt" --disk "$TMP_CLIP_DIR/rootfs.raw" --dns-port 0 --clipboard-file "$CLIP_FILE" >"$TMP_CLIP_DIR/daemon.log" 2>&1 &
CLIP_DAEMON_PID=$!

READY=0
for _ in $(seq 1 120); do
  if [ -S "$TMP_CLIP_DIR/rt/run/docker.sock" ]; then
    if "$BCRATE" status --data-dir "$TMP_CLIP_DIR/rt" 2>/dev/null | grep -q "ready"; then
      READY=1
      break
    fi
  fi
  sleep 0.2
done
if [ "$READY" != "1" ]; then
  echo "error: isolated clipboard verification daemon did not become ready" >&2
  cat "$TMP_CLIP_DIR/daemon.log" >&2 || true
  exit 1
fi

"$BCRATE" machine create clipvm --distro alpine --data-dir "$TMP_CLIP_DIR/rt" >/dev/null
"$BCRATE" machine start clipvm --data-dir "$TMP_CLIP_DIR/rt" >/dev/null

# Verify non-destructive CLIP_GET and CLIP_SET directly inside the live Linux VM over /run/bloodcrate-clip.sock
# using BusyBox nc `local:` Unix domain sockets without touching the macOS general pasteboard.
CLIP_READ_OUT="$("$BCRATE" run clipvm --no-tty --data-dir "$TMP_CLIP_DIR/rt" -- sh -c 'printf "G" | nc local:/run/bloodcrate-clip.sock')"
if [ "$CLIP_READ_OUT" != "HOST_TO_GUEST_ISOLATED_OK" ]; then
  echo "error: guest-side isolated CLIP_GET failed (got='$CLIP_READ_OUT')" >&2
  exit 1
fi
"$BCRATE" run clipvm --no-tty --data-dir "$TMP_CLIP_DIR/rt" -- sh -c 'printf "SGUEST_TO_HOST_ISOLATED_OK" | nc local:/run/bloodcrate-clip.sock'
SAVED_CLIP=""
for _ in $(seq 1 30); do
  SAVED_CLIP="$(cat "$CLIP_FILE" 2>/dev/null || true)"
  if [ "$SAVED_CLIP" = "GUEST_TO_HOST_ISOLATED_OK" ]; then
    break
  fi
  sleep 0.1
done
if [ "$SAVED_CLIP" != "GUEST_TO_HOST_ISOLATED_OK" ]; then
  echo "error: guest-side isolated CLIP_SET failed (file='$SAVED_CLIP')" >&2
  exit 1
fi

# Verify live POST /_bloodcrate/clipboard {"enabled":false} blocks guest CLIP_GET immediately.
python3 - "$TMP_CLIP_DIR/rt/run/docker.sock" <<'PY'
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sys.argv[1])
body = b'{"enabled":false}'
s.sendall(
    f"POST /_bloodcrate/clipboard HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode()
    + body
)
resp = s.recv(4096)
s.close()
assert b"200 OK" in resp and b'"clipboard_enabled":false' in resp, resp
PY
CLIP_DISABLED_OUT="$("$BCRATE" run clipvm --no-tty --data-dir "$TMP_CLIP_DIR/rt" -- sh -c 'printf "G" | nc local:/run/bloodcrate-clip.sock')"
if [ -n "$CLIP_DISABLED_OUT" ]; then
  echo "error: expected empty CLIP_GET when clipboard disabled, got '$CLIP_DISABLED_OUT'" >&2
  exit 1
fi

"$BCRATE" machine stop clipvm --data-dir "$TMP_CLIP_DIR/rt" >/dev/null
"$BCRATE" stop --data-dir "$TMP_CLIP_DIR/rt" >/dev/null 2>&1 || true
CLIP_DAEMON_PID=""
echo "    isolated guest-to-host clipboard round-trip & live toggle verified (developer macOS pasteboard untouched)"
echo "All BloodCrate GUI & clipboard E2E checks passed."
