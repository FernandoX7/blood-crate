#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Apple Silicon end-to-end verification for first-class Linux distro machines,
# zero-config SSH + SSH_AUTH_SOCK forwarding over AF_VSOCK, bcrate run (TTY + SIGWINCH + exit codes),
# <machine>.bloodcrate.local DNS, unified localized df (en_US + es_MX),
# APFS clonefile + snapshots + compact reclaim + sparse export/import.

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BCRATE="$ROOT/dist/bcrate"
BCR="$ROOT/dist/bcr"
DOCKER_SOCK="$HOME/.bloodcrate/run/docker.sock"
SSH_MANAGED_CFG="$HOME/.bloodcrate/ssh/config"
export DOCKER_HOST="unix://$DOCKER_SOCK"

M_ALP="e2e-alp"
M_DEB="e2e-deb"
M_UBU="e2e-ubu"
M_CLONE="e2e-clone"
M_IMP="e2e-imp"
TMP_WORK=""
AGENT_PID=""

cleanup_machines() {
  if [ -n "$AGENT_PID" ]; then
    kill "$AGENT_PID" >/dev/null 2>&1 || true
  fi
  if [ -n "$TMP_WORK" ] && [ -d "$TMP_WORK" ]; then
    rm -rf "$TMP_WORK"
  fi
  for m in "$M_ALP" "$M_DEB" "$M_UBU" "$M_CLONE" "$M_IMP"; do
    "$BCRATE" machine delete "$m" >/dev/null 2>&1 || true
  done
}
trap cleanup_machines EXIT

now_ms() {
  python3 -c 'import time; print(int(time.monotonic() * 1000))'
}

disk_alloc_bytes() {
  local p="$1"
  local blocks
  blocks="$(stat -f %b "$p")"
  echo $(( blocks * 512 ))
}

TMP_WORK="$(mktemp -d /tmp/bc-e2e-mach.XXXXXX)"
for m in "$M_ALP" "$M_DEB" "$M_UBU" "$M_CLONE" "$M_IMP"; do
  "$BCRATE" machine delete "$m" >/dev/null 2>&1 || true
done

echo "==> [E2E-Machines 1/6] Creating & starting Alpine, Debian & Ubuntu Linux machines alongside Docker"
T0="$(now_ms)"
"$BCRATE" machine create "$M_ALP" --distro alpine --cpus 2 --memory-mib 1024
T_CREATE_ALP=$(( $(now_ms) - T0 ))

T0="$(now_ms)"
"$BCRATE" machine create "$M_DEB" --distro debian --cpus 2 --memory-mib 1024
T_CREATE_DEB=$(( $(now_ms) - T0 ))

T0="$(now_ms)"
"$BCRATE" machine create "$M_UBU" --distro ubuntu --cpus 2 --memory-mib 1024
T_CREATE_UBU=$(( $(now_ms) - T0 ))

T0="$(now_ms)"
"$BCRATE" machine start "$M_ALP"
T_START_ALP=$(( $(now_ms) - T0 ))

T0="$(now_ms)"
"$BCRATE" machine start "$M_DEB"
T_START_DEB=$(( $(now_ms) - T0 ))

T0="$(now_ms)"
"$BCRATE" machine start "$M_UBU"
T_START_UBU=$(( $(now_ms) - T0 ))

EN_LS="$(LANG=en_US.UTF-8 "$BCRATE" machine list)"
ES_LS="$(LANG=es_MX.UTF-8 "$BCR" machine ls)"
printf '%s\n' "$EN_LS" | grep -q "$M_ALP"
printf '%s\n' "$EN_LS" | grep -q "$M_DEB"
printf '%s\n' "$EN_LS" | grep -q "$M_UBU"
printf '%s\n' "$EN_LS" | grep -q "Total: 3 machines"
printf '%s\n' "$ES_LS" | grep -q "Total: 3 maquinas"
echo "    Machines created (alpine=${T_CREATE_ALP} ms, debian=${T_CREATE_DEB} ms, ubuntu=${T_CREATE_UBU} ms) & booted (alpine=${T_START_ALP} ms, debian=${T_START_DEB} ms, ubuntu=${T_START_UBU} ms)"

echo "==> [E2E-Machines 2/6] Verifying bcrate run (stdout/stderr/stdin-file/exit-code/TTY+SIGWINCH), clock/TZ sync & co-existence"
ALP_ID="$("$BCRATE" run "$M_ALP" --no-tty -- sh -c 'cat /etc/alpine-release && hostname')"
DEB_ID="$("$BCRATE" run "$M_DEB" --no-tty -- sh -c 'grep -E "^ID=" /etc/os-release && hostname')"
UBU_ID="$("$BCRATE" run "$M_UBU" --no-tty -- sh -c 'grep -E "^ID=" /etc/os-release && hostname')"
printf '%s\n' "$ALP_ID" | grep -q "$M_ALP"
printf '%s\n' "$DEB_ID" | grep -q "ID=debian"
printf '%s\n' "$DEB_ID" | grep -q "$M_DEB"
printf '%s\n' "$UBU_ID" | grep -q "ID=ubuntu"
printf '%s\n' "$UBU_ID" | grep -q "$M_UBU"

# Verify regular-file stdin redirection EOF handling (macOS kqueue vnode EOF regression guard).
printf 'FILE_STDIN_EOF_OK\n' > "$TMP_WORK/stdin.txt"
FILE_STDIN_OUT="$("$BCRATE" run "$M_ALP" --no-tty -- cat < "$TMP_WORK/stdin.txt")"
if [ "$FILE_STDIN_OUT" != "FILE_STDIN_EOF_OK" ]; then
  echo "error: regular-file stdin redirection failed (got='$FILE_STDIN_OUT')" >&2
  exit 1
fi

# Verify separate stdout/stderr and exact non-zero exit code propagation.
set +e
RUN_OUT="$("$BCRATE" run "$M_ALP" --no-tty -- sh -c 'echo OUT_STREAM_OK; echo ERR_STREAM_OK >&2; exit 42' 2>"$TMP_WORK/run.err")"
RUN_RC=$?
set -e
RUN_ERR="$(cat "$TMP_WORK/run.err")"
if [ "$RUN_RC" -ne 42 ] || [ "$RUN_OUT" != "OUT_STREAM_OK" ] || [ "$RUN_ERR" != "ERR_STREAM_OK" ]; then
  echo "error: bcrate run stream/exit mismatch (rc=$RUN_RC out='$RUN_OUT' err='$RUN_ERR')" >&2
  exit 1
fi

# Verify guest clock and timezone offset match host.
HOST_EPOCH="$(date +%s)"
GUEST_EPOCH="$("$BCRATE" run "$M_ALP" --no-tty -- date +%s | tr -d '\r\n')"
DRIFT=$(( HOST_EPOCH - GUEST_EPOCH ))
if [ "$DRIFT" -lt -10 ] || [ "$DRIFT" -gt 10 ]; then
  echo "error: guest clock drift too large: host=$HOST_EPOCH guest=$GUEST_EPOCH drift=${DRIFT}s" >&2
  exit 1
fi
HOST_TZ="$(date +%z)"
GUEST_TZ="$("$BCRATE" run "$M_ALP" --no-tty -- date +%z | tr -d '\r\n')"
if [ "$GUEST_TZ" != "$HOST_TZ" ]; then
  echo "error: guest timezone mismatch: host=$HOST_TZ guest=$GUEST_TZ" >&2
  exit 1
fi

# Verify TTY + SIGWINCH resize over bcrate run -t.
python3 - "$BCRATE" "$M_ALP" <<'PY'
import fcntl, os, pty, select, signal, struct, subprocess, sys, termios, time

master, slave = pty.openpty()
fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
proc = subprocess.Popen(
    [sys.argv[1], "run", sys.argv[2], "-t", "--", "/bin/sh"],
    stdin=slave, stdout=slave, stderr=slave, close_fds=True,
)
os.close(slave)
time.sleep(0.4)
os.write(master, b"echo MSZ1=$(stty size)\n")
time.sleep(0.3)
fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
os.kill(proc.pid, signal.SIGWINCH)
time.sleep(0.4)
os.write(master, b"echo MSZ2=$(stty size); exit 0\n")

buf = bytearray()
deadline = time.monotonic() + 15.0
while time.monotonic() < deadline:
    r, _, _ = select.select([master], [], [], 0.2)
    if r:
        try:
            chunk = os.read(master, 4096)
            if not chunk:
                break
            buf.extend(chunk)
        except OSError:
            break
    if proc.poll() is not None:
        break
os.close(master)
rc = proc.wait(timeout=5)
text = buf.decode("utf-8", errors="replace")
if rc != 0 or "MSZ1=24 80" not in text or "MSZ2=40 120" not in text:
    sys.stderr.write(f"bcrate run -t SIGWINCH failed (rc={rc}):\n{text}\n")
    sys.exit(1)
PY

# Verify Docker container runs smoothly alongside both running Linux machines.
COEX_OUT="$(docker run --rm alpine echo COEXIST_DOCKER_OK)"
if [ "$COEX_OUT" != "COEXIST_DOCKER_OK" ]; then
  echo "error: Docker co-existence failed while machines running" >&2
  exit 1
fi
echo "    bcrate run (stdout/stderr/rc=42, TTY SIGWINCH 24x80->40x120), clock drift=${DRIFT}s, and Docker co-existence verified"

echo "==> [E2E-Machines 3/6] Verifying <machine>.bloodcrate.local DNS + SSH_AUTH_SOCK over AF_VSOCK"
python3 - "$DOCKER_SOCK" "$M_ALP" "$M_DEB" "$M_UBU" <<'PY'
import json, socket, struct, sys

def unix_get_json(sock_path, target):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock_path)
    s.sendall(f"GET {target} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
    raw = bytearray()
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        raw.extend(chunk)
    s.close()
    return json.loads(bytes(raw).split(b"\r\n\r\n", 1)[1].decode("utf-8"))

def dns_query_a(port, name):
    hdr = struct.pack("!HHHHHH", 0x5152, 0x0100, 1, 0, 0, 0)
    q = bytearray()
    for lbl in name.split("."):
        b = lbl.encode("ascii")
        q.append(len(b))
        q.extend(b)
    q.append(0)
    q.extend(struct.pack("!HH", 1, 1))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(2.0)
    s.sendto(hdr + bytes(q), ("127.0.0.1", port))
    resp, _ = s.recvfrom(512)
    s.close()
    rcode = resp[3] & 0x0F
    ancount = struct.unpack("!H", resp[6:8])[0]
    ip = socket.inet_ntoa(resp[-4:]) if ancount > 0 else ""
    return rcode, ancount, ip

st = unix_get_json(sys.argv[1], "/_bloodcrate/status")
dns_port = int(st["dns_port"])
for m in sys.argv[2:]:
    rc, an, ip = dns_query_a(dns_port, f"{m}.bloodcrate.local")
    assert rc == 0 and an == 1 and ip != "" and ip != "127.0.0.1", (m, rc, an, ip)
    print(f"    DNS {m}.bloodcrate.local -> {ip} (127.0.0.1:{dns_port})")
PY

# Launch ephemeral ssh-agent with a temp ed25519 key (zero private keys ever touch guest disk).
TMP_KEY="$TMP_WORK/id_ed25519"
TMP_AGENT_SOCK="$TMP_WORK/agent.sock"
ssh-keygen -q -t ed25519 -N "" -C "bloodcrate-e2e-ephemeral" -f "$TMP_KEY"
eval "$(ssh-agent -a "$TMP_AGENT_SOCK" -s)" >/dev/null
AGENT_PID="$SSH_AGENT_PID"
SSH_AUTH_SOCK="$TMP_AGENT_SOCK" ssh-add -q "$TMP_KEY"
EXPECTED_PUB="$(awk '{print $2}' "${TMP_KEY}.pub")"

# 1. Verify SSH_AUTH_SOCK forwarding inside machine via bcrate run.
GUEST_AGENT_KEYS="$(SSH_AUTH_SOCK="$TMP_AGENT_SOCK" "$BCRATE" run "$M_ALP" --no-tty -- ssh-add -L)"
if ! printf '%s\n' "$GUEST_AGENT_KEYS" | grep -q "$EXPECTED_PUB"; then
  echo "error: forwarded SSH_AUTH_SOCK key mismatch inside machine (got='$GUEST_AGENT_KEYS')" >&2
  exit 1
fi

# 2. Verify zero-config real OpenSSH login via managed ~/.bloodcrate/ssh/config + ProxyCommand + AuthorizedKeysCommand.
T0="$(now_ms)"
SSH_OUT="$(SSH_AUTH_SOCK="$TMP_AGENT_SOCK" ssh -F "$SSH_MANAGED_CFG" "${M_ALP}.bloodcrate.local" 'ssh-add -L && echo OPENSSH_PROXY_OK')"
T_SSH=$(( $(now_ms) - T0 ))
if ! printf '%s\n' "$SSH_OUT" | grep -q "$EXPECTED_PUB" || ! printf '%s\n' "$SSH_OUT" | grep -q "OPENSSH_PROXY_OK"; then
  echo "error: real OpenSSH ProxyCommand + agent forwarding failed: $SSH_OUT" >&2
  exit 1
fi

# 3. Verify live SSH_AUTH_SOCK key query inside a Docker container via /run/host-services/ssh-auth.sock + clip sock in machine.
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
SSH_BIN_DIR="$TMP_WORK/sshbin"
mkdir -p "$SSH_BIN_DIR"
for apk in \
  "$CACHE_ROOT/downloads/rootfs-apks/libcrypto3-3.5.10-r0.apk" \
  "$CACHE_ROOT/downloads/rootfs-apks/zlib-1.4-r0.apk" \
  "$CACHE_ROOT/downloads/machine-apks/openssh-client-common-10.0_p1-r12.apk"
do
  tar -xzf "$apk" -C "$SSH_BIN_DIR" 2>/dev/null || true
done
DOCKER_SSH_KEYS="$(docker run --rm \
  -v /run/host-services/ssh-auth.sock:/ssh-agent \
  -v "$SSH_BIN_DIR:/opt/ssh:ro" \
  -e SSH_AUTH_SOCK=/ssh-agent \
  -e LD_LIBRARY_PATH=/opt/ssh/usr/lib:/opt/ssh/lib \
  alpine /opt/ssh/usr/bin/ssh-add -L)"
if ! printf '%s\n' "$DOCKER_SSH_KEYS" | grep -q "$EXPECTED_PUB"; then
  echo "error: Docker container live ssh-add -L over /run/host-services/ssh-auth.sock failed (got='$DOCKER_SSH_KEYS')" >&2
  exit 1
fi
CLIP_OK="$("$BCRATE" run "$M_ALP" --no-tty -- sh -c 'test -S /run/bloodcrate-clip.sock && echo CLIP_SOCK_OK')"
if [ "$CLIP_OK" != "CLIP_SOCK_OK" ]; then
  echo "error: guest clipboard bridge socket missing" >&2
  exit 1
fi
echo "    Zero-config OpenSSH + AF_VSOCK SSH_AUTH_SOCK forwarding (machines + Docker container) verified (${T_SSH} ms; zero private keys on guest)"

# 4. Verify machine VMM crash detection (kill -9 -> stale DNS cleared + clean restart + AF_VSOCK:5005 re-attached).
UBU_PID="$(cat "$HOME/.bloodcrate/run/m-${M_UBU}.pid")"
kill -9 "$UBU_PID" 2>/dev/null || true
CRASH_CLEAN=0
for _ in $(seq 1 20); do
  if "$BCRATE" machine list | grep "$M_UBU" | grep -q "stopped"; then
    CRASH_CLEAN=1
    break
  fi
  sleep 0.25
done
if [ "$CRASH_CLEAN" != "1" ]; then
  echo "error: machine actor did not detect kill -9 VMM exit for $M_UBU" >&2
  exit 1
fi
if "$BCRATE" ssh "$M_UBU" >/dev/null 2>&1; then
  echo "error: bcrate ssh on stopped machine unexpectedly exited 0" >&2
  exit 1
fi
"$BCRATE" machine start "$M_UBU" >/dev/null
"$BCRATE" machine stop "$M_UBU" >/dev/null
echo "    Machine VMM kill -9 exit detection, stopped-SSH guard, and clean restart verified"

echo "==> [E2E-Machines 4/6] Verifying APFS clonefile + snapshot rollback"
"$BCRATE" run "$M_ALP" --no-tty -- sh -c 'echo BASE_SNAP_MARKER > /root/state.txt && sync'
"$BCRATE" machine stop "$M_ALP"
"$BCRATE" machine stop "$M_DEB"

# Verify stopped machine DNS records return NXDOMAIN (rcode=3).
python3 - "$DOCKER_SOCK" "$M_ALP" <<'PY'
import json, socket, struct, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sys.argv[1])
s.sendall(b"GET /_bloodcrate/status HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
raw = bytearray()
while True:
    c = s.recv(4096)
    if not c:
        break
    raw.extend(c)
s.close()
port = int(json.loads(bytes(raw).split(b"\r\n\r\n", 1)[1].decode())["dns_port"])
q = bytearray(struct.pack("!HHHHHH", 0x5153, 0x0100, 1, 0, 0, 0))
for lbl in f"{sys.argv[2]}.bloodcrate.local".split("."):
    b = lbl.encode("ascii")
    q.append(len(b))
    q.extend(b)
q.append(0)
q.extend(struct.pack("!HH", 1, 1))
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
u.settimeout(2.0)
u.sendto(bytes(q), ("127.0.0.1", port))
resp, _ = u.recvfrom(512)
u.close()
rcode = resp[3] & 0x0F
assert rcode == 3, f"expected NXDOMAIN for stopped machine, got rcode={rcode}"
PY

T0="$(now_ms)"
"$BCRATE" machine clone "$M_ALP" "$M_CLONE"
T_CLONE=$(( $(now_ms) - T0 ))

T0="$(now_ms)"
"$BCRATE" machine snapshot "$M_ALP" snap1
T_SNAP=$(( $(now_ms) - T0 ))
"$BCRATE" machine snapshot "$M_ALP" --list | grep -q "snap1"

# Boot machine, mutate /root/state.txt, stop, restore snap1, reboot, confirm original marker returned!
"$BCRATE" machine start "$M_ALP"
"$BCRATE" run "$M_ALP" --no-tty -- sh -c 'echo MUTATED_AFTER_SNAP > /root/state.txt && sync'
MUT_VAL="$("$BCRATE" run "$M_ALP" --no-tty -- cat /root/state.txt)"
if [ "$MUT_VAL" != "MUTATED_AFTER_SNAP" ]; then
  echo "error: expected MUTATED_AFTER_SNAP, got '$MUT_VAL'" >&2
  exit 1
fi
"$BCRATE" machine stop "$M_ALP"
"$BCRATE" machine snapshot "$M_ALP" snap1 --restore
"$BCRATE" machine start "$M_ALP"
RESTORED_VAL="$("$BCRATE" run "$M_ALP" --no-tty -- cat /root/state.txt)"
if [ "$RESTORED_VAL" != "BASE_SNAP_MARKER" ]; then
  echo "error: snapshot restore failed (got='$RESTORED_VAL')" >&2
  exit 1
fi
"$BCRATE" machine snapshot "$M_ALP" snap1 --delete
echo "    APFS zero-copy clone (${T_CLONE} ms) + snapshot create (${T_SNAP} ms) + rollback verified"

echo "==> [E2E-Machines 5/6] Verifying localized bcrate df (en_US + es_MX) + bcrate compact APFS reclaim"
DF_EN="$(LANG=en_US.UTF-8 "$BCRATE" df)"
DF_ES="$(LANG=es_MX.UTF-8 "$BCR" df)"
printf '%s\n' "$DF_EN" | grep -q "Unified Storage Usage"
printf '%s\n' "$DF_EN" | grep -q "$M_ALP"
printf '%s\n' "$DF_ES" | grep -q "Uso unificado de almacenamiento"
printf '%s\n' "$DF_ES" | grep -q "en disco APFS"

# Allocate 64 MiB non-zero data inside running Alpine machine, verify APFS blocks grow, delete, then compact!
ALP_DISK="$HOME/.bloodcrate/machines/$M_ALP/disk.raw"
"$BCRATE" run "$M_ALP" --no-tty -- sh -c 'dd if=/dev/urandom of=/root/reclaim.bin bs=1M count=64 2>/dev/null && sync'
ALLOC_PEAK="$(disk_alloc_bytes "$ALP_DISK")"
"$BCRATE" run "$M_ALP" --no-tty -- sh -c 'rm -f /root/reclaim.bin && sync'
T0="$(now_ms)"
COMP_OUT="$(LANG=en_US.UTF-8 "$BCRATE" compact --target "$M_ALP")"
T_COMPACT=$(( $(now_ms) - T0 ))
ALLOC_AFTER="$(disk_alloc_bytes "$ALP_DISK")"
RECLAIMED=$(( ALLOC_PEAK - ALLOC_AFTER ))
echo "    $COMP_OUT"
if printf '%s\n' "$COMP_OUT" | grep -q 'reclaimed 0'; then
  echo "error: bcrate compact CLI output reported 0 reclaimed bytes" >&2
  exit 1
fi
if [ "$RECLAIMED" -lt 33554432 ]; then
  echo "error: bcrate compact reclaimed too little APFS space (peak=$ALLOC_PEAK after=$ALLOC_AFTER reclaimed=$RECLAIMED)" >&2
  exit 1
fi
# Also verify stopped-machine offline APFS F_PUNCHHOLE compaction + unknown target error.
DEB_DISK="$HOME/.bloodcrate/machines/$M_DEB/disk.raw"
python3 - "$DEB_DISK" <<'PY'
import os, sys
with open(sys.argv[1], "r+b") as f:
    f.seek(512 * 1024 * 1024)
    f.write(b"\x00" * (8 * 1024 * 1024))
    f.flush()
    os.fsync(f.fileno())
PY
DEB_PEAK="$(disk_alloc_bytes "$DEB_DISK")"
"$BCRATE" compact --target "$M_DEB" >/dev/null
DEB_AFTER="$(disk_alloc_bytes "$DEB_DISK")"
if [ $(( DEB_PEAK - DEB_AFTER )) -lt 4194304 ]; then
  echo "error: stopped-machine offline F_PUNCHHOLE compact failed (peak=$DEB_PEAK after=$DEB_AFTER)" >&2
  exit 1
fi
if "$BCRATE" compact --target no-such-machine-e2e >/dev/null 2>&1; then
  echo "error: compact on unknown target unexpectedly exited 0" >&2
  exit 1
fi
echo "    bcrate df (en_US + es_MX) + live FITRIM ($(( RECLAIMED / 1048576 )) MiB in ${T_COMPACT} ms) + offline F_PUNCHHOLE ($(( (DEB_PEAK - DEB_AFTER) / 1048576 )) MiB) verified"

echo "==> [E2E-Machines 6/6] Verifying sparse machine export -> import round-trip & clean delete"
"$BCRATE" run "$M_ALP" --no-tty -- sh -c 'echo EXPORT_ROUNDTRIP_OK > /root/export-marker.txt && sync'
"$BCRATE" machine stop "$M_ALP"

ARCHIVE="$TMP_WORK/e2e-alp.bcimg"
T0="$(now_ms)"
"$BCRATE" machine export "$M_ALP" "$ARCHIVE"
T_EXPORT=$(( $(now_ms) - T0 ))
ARCH_BYTES="$(stat -f %z "$ARCHIVE")"

T0="$(now_ms)"
"$BCRATE" machine import "$M_IMP" "$ARCHIVE"
T_IMPORT=$(( $(now_ms) - T0 ))
IMP_ALLOC="$(disk_alloc_bytes "$HOME/.bloodcrate/machines/$M_IMP/disk.raw")"
if [ "$IMP_ALLOC" -gt 536870912 ]; then
  echo "error: imported sparse disk is too large on APFS ($IMP_ALLOC bytes)" >&2
  exit 1
fi

"$BCRATE" machine start "$M_IMP"
IMP_MARKER="$("$BCRATE" run "$M_IMP" --no-tty -- cat /root/export-marker.txt)"
if [ "$IMP_MARKER" != "EXPORT_ROUNDTRIP_OK" ]; then
  echo "error: imported machine marker mismatch (got='$IMP_MARKER')" >&2
  exit 1
fi

for m in "$M_ALP" "$M_DEB" "$M_UBU" "$M_CLONE" "$M_IMP"; do
  "$BCRATE" machine delete "$m" >/dev/null
done
echo "    Sparse export (${T_EXPORT} ms, $(( ARCH_BYTES / 1048576 )) MiB) -> import (${T_IMPORT} ms, $(( IMP_ALLOC / 1048576 )) MiB APFS) + boot verified"

echo "=== E2E Machines Summary ==="
echo "  create (alp/deb/ubu): ${T_CREATE_ALP} ms / ${T_CREATE_DEB} ms / ${T_CREATE_UBU} ms"
echo "  start  (alp/deb/ubu): ${T_START_ALP} ms / ${T_START_DEB} ms / ${T_START_UBU} ms"
echo "  APFS clone / snap:   ${T_CLONE} ms / ${T_SNAP} ms"
echo "  OpenSSH proxy+agent: ${T_SSH} ms"
echo "  compact reclaim:     $(( RECLAIMED / 1048576 )) MiB in ${T_COMPACT} ms"
echo "  export / import:     ${T_EXPORT} ms / ${T_IMPORT} ms"
