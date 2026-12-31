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
  blood build --release --opt 3 --lto thin bloodcrate_gui.main -o "$GUI_BIN"
fi
HELP_EN="$(LANG=en_US.UTF-8 "$GUI_BIN" --help)"
HELP_ES="$(LANG=es_MX.UTF-8 "$GUI_BIN" --help)"
[[ "$HELP_EN" == *"Blood Crate - Apple Silicon Linux & Containers"* ]]
[[ "$HELP_ES" == *"Blood Crate - Linux y contenedores en Apple Silicon"* ]]
LANG=en_US.UTF-8 "$GUI_BIN" --theme dark --smoke-ms 700
LANG=es_MX.UTF-8 "$GUI_BIN" --theme light --smoke-ms 700
LANG=en_US.UTF-8 "$GUI_BIN" --theme dark --tab activity --smoke-ms 700
LANG=es_MX.UTF-8 "$GUI_BIN" --theme light --tab networks --smoke-ms 700
LANG=en_US.UTF-8 "$GUI_BIN" --theme dark --tab builds --smoke-ms 700
echo "    live Metal window + NSStatusItem menu bar smoke passed (en/Dark, es/Light, Activity/Networks/Builds)"

echo "==> [E2E-GUI 3/4] Verifying live daemon toggles, validation & container exec 101 PTY upgrade"
python3 - "$DOCKER_SOCK" <<'PY'
import json, socket, sys, time

def unix_req(sock_path, method, target, body=b""):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10.0)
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
    if b"transfer-encoding: chunked" in head.lower():
        dec = bytearray()
        idx = 0
        while idx < len(payload):
            nl = payload.find(b"\r\n", idx)
            if nl < 0:
                break
            sz = int(payload[idx:nl].split(b";", 1)[0].strip(), 16)
            idx = nl + 2
            if sz == 0:
                break
            dec.extend(payload[idx:idx + sz])
            idx += sz + 2
        payload = bytes(dec)
    return status, (json.loads(payload.decode()) if payload.strip() else {})

sock = sys.argv[1]
st0, d0 = unix_req(sock, "GET", "/_bloodcrate/status")
assert st0 == 200 and d0["clipboard_enabled"] is True, (st0, d0)

# Reject malformed payloads cleanly (400) rather than silently disabling.
st_bad_c, _ = unix_req(sock, "POST", "/_bloodcrate/clipboard", b'{}')
assert st_bad_c == 400, st_bad_c
st_bad_r, _ = unix_req(sock, "POST", "/_bloodcrate/rosetta", b'{}')
assert st_bad_r == 400, st_bad_r

st1, d1 = unix_req(sock, "POST", "/_bloodcrate/clipboard", b'{"enabled":false}')
assert st1 == 200 and d1["clipboard_enabled"] is False, (st1, d1)
st2, d2 = unix_req(sock, "GET", "/_bloodcrate/status")
assert st2 == 200 and d2["clipboard_enabled"] is False, (st2, d2)

st3, d3 = unix_req(sock, "POST", "/_bloodcrate/clipboard", b'{"enabled":true}')
assert st3 == 200 and d3["clipboard_enabled"] is True, (st3, d3)

# Verify Rosetta toggle updates rosetta_configured + rosetta_restart_required without snapping back, then restore.
cur_ros = bool(d0.get("rosetta_configured", d0.get("rosetta_enabled", False)))
flipped = not cur_ros
st4, d4 = unix_req(sock, "POST", "/_bloodcrate/rosetta", json.dumps({"enabled": flipped, "restart": False}).encode())
assert st4 == 200 and d4["ok"] is True and d4["rosetta_configured"] is flipped, (st4, d4)
st5, d5 = unix_req(sock, "GET", "/_bloodcrate/status")
assert st5 == 200 and d5["rosetta_configured"] is flipped and d5["rosetta_restart_required"] is True, (st5, d5)
st6, d6 = unix_req(sock, "POST", "/_bloodcrate/rosetta", json.dumps({"enabled": cur_ros, "restart": False}).encode())
assert st6 == 200 and d6["rosetta_configured"] is cur_ros, (st6, d6)
st7, d7 = unix_req(sock, "GET", "/_bloodcrate/status")
assert st7 == 200 and d7["rosetta_configured"] is cur_ros and d7["rosetta_restart_required"] is False, (st7, d7)

# Verify live Docker container exec 101 Upgrade + PTY resize (exact wire sequence used by app/gui term_worker).
st_c, dc = unix_req(sock, "POST", "/containers/create", json.dumps({"Image": "alpine:latest", "Cmd": ["sleep", "30"]}).encode())
assert st_c == 201 and dc.get("Id"), (st_c, dc)
cid = dc["Id"]
try:
    st_s, _ = unix_req(sock, "POST", f"/containers/{cid}/start")
    assert st_s in (204, 304), st_s
    st_ec, dec = unix_req(sock, "POST", f"/containers/{cid}/exec", json.dumps({
        "AttachStdin": True, "AttachStdout": True, "AttachStderr": True, "Tty": True, "Cmd": ["/bin/sh"]
    }).encode())
    assert st_ec == 201 and dec.get("Id"), (st_ec, dec)
    eid = dec["Id"]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5.0)
    s.connect(sock)
    sbody = b'{"Detach":false,"Tty":true}'
    s.sendall(
        f"POST /exec/{eid}/start HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: tcp\r\nContent-Type: application/json\r\nContent-Length: {len(sbody)}\r\n\r\n".encode()
        + sbody
    )
    head = b""
    while b"\r\n\r\n" not in head:
        chunk = s.recv(1024)
        if not chunk:
            break
        head += chunk
    assert head.startswith(b"HTTP/1.1 101 "), head
    st_rz, _ = unix_req(sock, "POST", f"/exec/{eid}/resize?h=14&w=96")
    assert st_rz in (200, 201, 204), st_rz
    s.sendall(b"printf 'GUI_EXEC_OUT_%s\\n' OK; exit\r")
    out = bytearray(head.split(b"\r\n\r\n", 1)[1])
    t0 = time.time()
    while time.time() - t0 < 4.0:
        try:
            chunk = s.recv(4096)
            if not chunk:
                break
            out.extend(chunk)
            if b"GUI_EXEC_OUT_OK" in out:
                break
        except socket.timeout:
            break
    s.close()
    assert b"GUI_EXEC_OUT_OK" in out, repr(bytes(out))

    # Verify Phase 13 on-demand inspect, streaming image .tar export, and volume clone/export routes.
    st_ci, d_ci = unix_req(sock, "GET", f"/containers/{cid}/json")
    assert st_ci == 200 and d_ci.get("Id") == cid and d_ci.get("State", {}).get("Running") is True, (st_ci, d_ci)
    st_ii, d_ii = unix_req(sock, "GET", "/images/alpine:latest/json")
    assert st_ii == 200 and str(d_ii.get("Id", "")).startswith("sha256:") and int(d_ii.get("Size", 0)) > 0, (st_ii, d_ii)

    import io, os, shutil, tarfile, tempfile
    s_tar = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s_tar.settimeout(30.0)
    s_tar.connect(sock)
    s_tar.sendall(b"GET /images/alpine:latest/get HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
    raw_tar = bytearray()
    while True:
        chunk = s_tar.recv(65536)
        if not chunk:
            break
        raw_tar.extend(chunk)
    s_tar.close()
    th, tp = bytes(raw_tar).split(b"\r\n\r\n", 1)
    assert int(th.split(b" ", 2)[1]) == 200, th[:120]
    if b"transfer-encoding: chunked" in th.lower():
        dec = bytearray()
        idx = 0
        while idx < len(tp):
            nl = tp.find(b"\r\n", idx)
            sz = int(tp[idx:nl].split(b";", 1)[0].strip(), 16)
            idx = nl + 2
            if sz == 0:
                break
            dec.extend(tp[idx:idx + sz])
            idx += sz + 2
        tp = bytes(dec)
    with tarfile.open(fileobj=io.BytesIO(tp), mode="r:") as tf:
        assert "manifest.json" in tf.getnames(), tf.getnames()[:10]
    s_tar2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s_tar2.settimeout(30.0)
    s_tar2.connect(sock)
    s_tar2.sendall(b"GET /images/get?names=alpine:latest HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
    raw_tar2 = bytearray()
    while True:
        chunk = s_tar2.recv(65536)
        if not chunk:
            break
        raw_tar2.extend(chunk)
    s_tar2.close()
    th2, tp2 = bytes(raw_tar2).split(b"\r\n\r\n", 1)
    assert int(th2.split(b" ", 2)[1]) == 200 and len(tp2) > 10000, th2[:120]

    # Verify Phase 14 live telemetry (/containers/{id}/stats, /_bloodcrate/activity), Docker Networks & BuildKit routes.
    st_act, d_act = unix_req(sock, "GET", "/_bloodcrate/activity")
    assert st_act == 200 and d_act.get("docker_vm", {}).get("running") is True and int(d_act["docker_vm"].get("pid", 0)) > 0, (st_act, d_act)
    s_st = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s_st.settimeout(8.0)
    s_st.connect(sock)
    s_st.sendall(f"GET /containers/{cid}/stats?stream=1 HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    st_buf = bytearray()
    t_st = time.time()
    while time.time() - t_st < 6.0:
        chunk = s_st.recv(8192)
        if not chunk:
            break
        st_buf.extend(chunk)
        if b'"cpu_stats"' in st_buf and b'"memory_stats"' in st_buf:
            break
    s_st.close()
    assert b"200 OK" in st_buf and b'"cpu_stats"' in st_buf, bytes(st_buf[:240])

    net_name = "bc-e2e-p14-net"
    st_nl, d_nl = unix_req(sock, "GET", "/networks")
    assert st_nl == 200 and any(n.get("Name") == "bridge" for n in d_nl), (st_nl, len(d_nl))
    st_nc, d_nc = unix_req(sock, "POST", "/networks/create", json.dumps({"Name": net_name, "Driver": "bridge"}).encode())
    assert st_nc in (200, 201) and d_nc.get("Id"), (st_nc, d_nc)
    nid = d_nc["Id"]
    try:
        st_ni, d_ni = unix_req(sock, "GET", f"/networks/{nid}")
        assert st_ni == 200 and d_ni.get("Name") == net_name and d_ni.get("Driver") == "bridge", (st_ni, d_ni)
    finally:
        st_nd, _ = unix_req(sock, "DELETE", f"/networks/{nid}")
        assert st_nd in (200, 204), st_nd

    st_bl, d_bl = unix_req(sock, "GET", "/_bloodcrate/builds")
    assert st_bl == 200 and isinstance(d_bl.get("builds"), list), (st_bl, d_bl)
    st_bl400, _ = unix_req(sock, "GET", "/_bloodcrate/builds/..bad/logs")
    assert st_bl400 == 400, st_bl400
    st_bl400b, _ = unix_req(sock, "GET", "/_bloodcrate/builds?builder=--evil")
    assert st_bl400b == 400, st_bl400b
    st_bl400c, _ = unix_req(sock, "GET", "/_bloodcrate/builds/validref123/logs?builder=--evil")
    assert st_bl400c == 400, st_bl400c
    st_bl404, _ = unix_req(sock, "GET", "/_bloodcrate/builds/nonexistentbuildid999/logs")
    assert st_bl404 == 404, st_bl404

    vol_src, vol_dst = "bc-e2e-p13-src", "bc-e2e-p13-clone"
    unix_req(sock, "DELETE", f"/volumes/{vol_dst}?force=1")
    unix_req(sock, "DELETE", f"/volumes/{vol_src}?force=1")
    tmp_exp = tempfile.mkdtemp(prefix="bc-e2e-vol-", dir="/tmp")
    try:
        st_vc, _ = unix_req(sock, "POST", "/volumes/create", json.dumps({"Name": vol_src, "Labels": {"phase": "13"}}).encode())
        assert st_vc in (200, 201), st_vc
        # Populate source volume with real data to verify clone preserves both labels and files.
        st_pop, d_pop = unix_req(sock, "POST", "/containers/create", json.dumps({
            "Image": "alpine:latest",
            "Cmd": ["/bin/sh", "-c", "printf 'PHASE13_VOL_OK' > /v/hello.txt"],
            "HostConfig": {"Binds": [f"{vol_src}:/v"]},
        }).encode())
        assert st_pop == 201 and d_pop.get("Id"), (st_pop, d_pop)
        pop_cid = d_pop["Id"]
        try:
            assert unix_req(sock, "POST", f"/containers/{pop_cid}/start")[0] in (204, 304)
            st_pw, d_pw = unix_req(sock, "POST", f"/containers/{pop_cid}/wait")
            assert st_pw == 200 and d_pw.get("StatusCode") == 0, (st_pw, d_pw)
        finally:
            unix_req(sock, "DELETE", f"/containers/{pop_cid}?force=1")
        st_vi, d_vi = unix_req(sock, "GET", f"/volumes/{vol_src}")
        assert st_vi == 200 and d_vi.get("Name") == vol_src and d_vi.get("Labels", {}).get("phase") == "13", (st_vi, d_vi)
        st_cl, d_cl = unix_req(sock, "POST", f"/_bloodcrate/volumes/{vol_src}/clone", json.dumps({"target": vol_dst}).encode())
        assert st_cl == 200 and d_cl.get("ok") is True and d_cl.get("target") == vol_dst, (st_cl, d_cl)
        st_cd, d_cd = unix_req(sock, "GET", f"/volumes/{vol_dst}")
        assert st_cd == 200 and d_cd.get("Labels", {}).get("phase") == "13", (st_cd, d_cd)
        st_cl409, _ = unix_req(sock, "POST", f"/_bloodcrate/volumes/{vol_src}/clone", json.dumps({"target": vol_dst}).encode())
        assert st_cl409 == 409, st_cl409
        st_cl400, _ = unix_req(sock, "POST", f"/_bloodcrate/volumes/{vol_src}/clone", json.dumps({"target": "../bad"}).encode())
        assert st_cl400 == 400, st_cl400
        out_gz = os.path.join(tmp_exp, "vol.tar.gz")
        st_ex, d_ex = unix_req(sock, "POST", f"/_bloodcrate/volumes/{vol_dst}/export", json.dumps({"output": out_gz}).encode())
        assert st_ex == 200 and d_ex.get("ok") is True and os.path.isfile(out_gz), (st_ex, d_ex)
        with tarfile.open(out_gz, "r:gz") as tf:
            assert tf.extractfile("./hello.txt").read() == b"PHASE13_VOL_OK"
        assert not [f for f in os.listdir(tmp_exp) if ".bcpart." in f]
        st_ex400, _ = unix_req(sock, "POST", f"/_bloodcrate/volumes/{vol_src}/export", json.dumps({"output": "rel.tar.gz"}).encode())
        assert st_ex400 == 400, st_ex400
    finally:
        unix_req(sock, "DELETE", f"/volumes/{vol_dst}?force=1")
        unix_req(sock, "DELETE", f"/volumes/{vol_src}?force=1")
        shutil.rmtree(tmp_exp, ignore_errors=True)
finally:
    unix_req(sock, "DELETE", f"/containers/{cid}?force=1")
PY
echo "    live toggles, 400 validation, Rosetta persistence, exec 101 PTY, and Phase 13 inspect/export/clone verified"

echo "==> [E2E-GUI 4/4] Verifying --no-clipboard boot + isolated guest-to-host clipboard round-trip"
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
TMP_CLIP_DIR="$(mktemp -d /tmp/bc-clip-e2e.XXXXXX)"
CLIP_FILE="$TMP_CLIP_DIR/isolated-clipboard.txt"
cp -c "$CACHE_ROOT/rootfs/rootfs.raw" "$TMP_CLIP_DIR/rootfs.raw"
printf 'HOST_TO_GUEST_ISOLATED_OK' > "$CLIP_FILE"
"$DAEMON_BIN" --data-dir "$TMP_CLIP_DIR/rt" --disk "$TMP_CLIP_DIR/rootfs.raw" --dns-port 0 --no-clipboard --clipboard-file "$CLIP_FILE" >"$TMP_CLIP_DIR/daemon.log" 2>&1 &
CLIP_DAEMON_PID=$!

READY=0
for _ in $(seq 1 120); do
  if [ -S "$TMP_CLIP_DIR/rt/run/docker.sock" ]; then
    CLIP_READY_OUT="$("$BCRATE" status --data-dir "$TMP_CLIP_DIR/rt" 2>/dev/null || true)"
    if [[ "$CLIP_READY_OUT" == *"ready"* ]]; then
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

# Verify --no-clipboard starts disabled in bcrate status and blocks CLIP_GET until re-enabled.
CLIP_ST_DIS="$(LANG=en_US.UTF-8 "$BCRATE" status --data-dir "$TMP_CLIP_DIR/rt")"
[[ "$CLIP_ST_DIS" == *"Clipboard bridge: disabled"* ]]
python3 - "$TMP_CLIP_DIR/rt/run/docker.sock" <<'PY'
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sys.argv[1])
body = b'{"enabled":true}'
s.sendall(
    f"POST /_bloodcrate/clipboard HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode()
    + body
)
resp = s.recv(4096)
s.close()
assert b"200 OK" in resp and b'"clipboard_enabled":true' in resp, resp
PY
CLIP_ST_EN="$(LANG=en_US.UTF-8 "$BCRATE" status --data-dir "$TMP_CLIP_DIR/rt")"
[[ "$CLIP_ST_EN" == *"Clipboard bridge: enabled"* ]]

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
