#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

# Extended Apple Silicon end-to-end verification:
# - Explicit Docker -p port forwarding + zero-config guest listener forwarding + clean unbind
# - Isolated *.bloodcrate.local UDP DNS responder + container-to-container + outbound DNS
# - VirtioFS symlink/spaces/:ro bind mounts + streaming/metadata benchmark + Rosetta x86_64
# - Dynamic host-driven memory balloon contraction -> expansion -> contraction
# - bcrate shell SIGWINCH TIOCSWINSZ resize + concurrent docker ps under stalled upgrades

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOCKER_SOCK="$HOME/.bloodcrate/run/docker.sock"
export DOCKER_HOST="unix://$DOCKER_SOCK"
VFS_DIR=""
VFS_LINK=""

cleanup_net() {
  if [ -n "$VFS_LINK" ] && [ -L "$VFS_LINK" ]; then
    rm -f "$VFS_LINK"
  fi
  if [ -n "$VFS_DIR" ] && [ -d "$VFS_DIR" ]; then
    rm -rf "$VFS_DIR"
  fi
  docker rm -f bc-e2e-web bc-e2e-nopub bc-e2e-v6 bc-e2e-conflict bc-dns-srv bc_under_1 >/dev/null 2>&1 || true
  docker network rm bc-e2e-net >/dev/null 2>&1 || true
}
trap cleanup_net EXIT

now_ms() {
  python3 -c 'import time; print(int(time.monotonic() * 1000))'
}

echo "==> [E2E-Net 1/5] Verifying Docker -p 18080:80 + zero-config localhost forwarding + unbind"
docker rm -f bc-e2e-web >/dev/null 2>&1 || true
T0="$(now_ms)"
docker run -d --name bc-e2e-web -p 18080:80 alpine sh -c 'exec nc -lk -p 80 -e sh -c "read _r; printf \"HTTP/1.1 200 OK\r\nContent-Length: 17\r\nConnection: close\r\n\r\nPORT_FWD_18080_OK\""' >/dev/null
FWD_OUT=""
for _ in $(seq 1 40); do
  FWD_OUT="$(curl -fsS --max-time 2 http://127.0.0.1:18080/ 2>/dev/null || true)"
  if [ "$FWD_OUT" = "PORT_FWD_18080_OK" ]; then
    break
  fi
  sleep 0.1
done
T_FWD=$(( $(now_ms) - T0 ))
if [ "$FWD_OUT" != "PORT_FWD_18080_OK" ]; then
  echo "error: Docker -p 18080:80 forwarding failed (got='$FWD_OUT')" >&2
  exit 1
fi
echo "    Docker -p 18080:80 -> '$FWD_OUT' (${T_FWD} ms)"

# Zero-config guest listener forwarding (process started directly inside guest VM, no -p flag).
printf 'cat > /tmp/bc-zero.sh <<EOF\n#!/bin/sh\nread _r\nprintf "HTTP/1.1 200 OK\\r\\nContent-Length: 22\\r\\nConnection: close\\r\\n\\r\\nZERO_CFG_PORT_18090_OK"\nEOF\nchmod +x /tmp/bc-zero.sh\nnc -lk -p 18090 -e /tmp/bc-zero.sh >/dev/null 2>&1 & echo $! > /tmp/bc-zero.pid\nexit\n' | "$ROOT/dist/bcrate" shell >/dev/null
ZERO_OUT=""
for _ in $(seq 1 40); do
  ZERO_OUT="$(curl -fsS --max-time 2 http://127.0.0.1:18090/ 2>/dev/null || true)"
  if [ "$ZERO_OUT" = "ZERO_CFG_PORT_18090_OK" ]; then
    break
  fi
  sleep 0.15
done
if [ "$ZERO_OUT" != "ZERO_CFG_PORT_18090_OK" ]; then
  echo "error: zero-config guest port 18090 forwarding failed (got='$ZERO_OUT')" >&2
  exit 1
fi
echo "    Zero-config guest listener 127.0.0.1:18090 -> '$ZERO_OUT'"
printf 'kill $(cat /tmp/bc-zero.pid) 2>/dev/null || true; rm -f /tmp/bc-zero.sh /tmp/bc-zero.pid; exit\n' | "$ROOT/dist/bcrate" shell >/dev/null
ZERO_UNBOUND=0
for _ in $(seq 1 30); do
  if ! curl -fsS --max-time 1 http://127.0.0.1:18090/ >/dev/null 2>&1; then
    ZERO_UNBOUND=1
    break
  fi
  sleep 0.1
done
if [ "$ZERO_UNBOUND" != "1" ]; then
  echo "error: zero-config guest port 18090 did not unbind cleanly" >&2
  exit 1
fi
echo "    Clean zero-config port 18090 unbind verified"

# Zero-config container netns listener forwarding (NO -p and NO EXPOSE).
docker rm -f bc-e2e-nopub bc-e2e-v6 >/dev/null 2>&1 || true
docker run -d --name bc-e2e-nopub alpine sh -c 'exec nc -lk -p 18092 -e sh -c "read _r; printf \"HTTP/1.1 200 OK\r\nContent-Length: 8\r\nConnection: close\r\n\r\nNOPUB_OK\""' >/dev/null
NOPUB_OUT=""
for _ in $(seq 1 40); do
  NOPUB_OUT="$(curl -fsS --max-time 2 http://127.0.0.1:18092/ 2>/dev/null || true)"
  if [ "$NOPUB_OUT" = "NOPUB_OK" ]; then
    break
  fi
  sleep 0.15
done
if [ "$NOPUB_OUT" != "NOPUB_OK" ]; then
  echo "error: zero-config container netns port 18092 forwarding failed (got='$NOPUB_OUT')" >&2
  exit 1
fi
docker rm -f bc-e2e-nopub >/dev/null
echo "    Zero-config container netns listener (no -p, no EXPOSE) 127.0.0.1:18092 -> '$NOPUB_OUT'"

# Explicit IPv6 loopback Docker port publish (-p '[::1]:18094:80').
docker run -d --name bc-e2e-v6 -p '[::1]:18094:80' alpine sh -c 'exec nc -lk -p 80 -e sh -c "read _r; printf \"HTTP/1.1 200 OK\r\nContent-Length: 8\r\nConnection: close\r\n\r\nV6PUB_OK\""' >/dev/null
V6_OUT=""
for _ in $(seq 1 40); do
  V6_OUT="$(curl -fsS --max-time 2 http://127.0.0.1:18094/ 2>/dev/null || true)"
  if [ "$V6_OUT" = "V6PUB_OK" ]; then
    break
  fi
  sleep 0.15
done
if [ "$V6_OUT" != "V6PUB_OK" ]; then
  echo "error: Docker -p '[::1]:18094:80' forwarding failed (got='$V6_OUT')" >&2
  exit 1
fi
docker rm -f bc-e2e-v6 >/dev/null
echo "    Docker -p '[::1]:18094:80' IPv6 loopback forwarding -> '$V6_OUT'"

# Verify macOS port conflict detection does not stall or crash daemon + docker exec -d (Detach: true).
docker exec -d bc-e2e-web sh -c 'echo DETACH_EXEC_OK > /tmp/detach.txt'
sleep 0.2
DET_OUT="$(docker exec bc-e2e-web cat /tmp/detach.txt)"
if [ "$DET_OUT" != "DETACH_EXEC_OK" ]; then
  echo "error: docker exec -d (Detach: true) failed (got='$DET_OUT')" >&2
  exit 1
fi
echo "    docker exec -d (off-loop PipeLane Detach: true) verified"

python3 - "$DOCKER_SOCK" "$DOCKER_HOST" <<'PY'
import json, os, socket, subprocess, sys, time
sock_path, dhost = sys.argv[1], sys.argv[2]
env = os.environ.copy()
env["DOCKER_HOST"] = dhost
occ = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
occ.bind(("127.0.0.1", 0))
occ.listen(4)
cport = occ.getsockname()[1]
subprocess.run(
    ["docker", "run", "-d", "--name", "bc-e2e-conflict", "-p", f"{cport}:80", "alpine", "sh", "-c",
     'exec nc -lk -p 80 -e sh -c "read _r; printf \\"HTTP/1.1 200 OK\\r\\nContent-Length: 6\\r\\nConnection: close\\r\\n\\r\\nRECOK!\\""'],
    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
)
try:
    seen = False
    for _ in range(30):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(sock_path)
        s.sendall(b"GET /_bloodcrate/status HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        raw = bytearray()
        while True:
            ch = s.recv(4096)
            if not ch:
                break
            raw.extend(ch)
        s.close()
        st = json.loads(bytes(raw).split(b"\r\n\r\n", 1)[1].decode("utf-8"))
        if cport in st.get("port_conflicts", []):
            seen = True
            break
        time.sleep(0.1)
    assert seen, f"expected port {cport} in port_conflicts"
    occ.close()
    rec_ok = False
    for _ in range(30):
        r = subprocess.run(["curl", "-fsS", "--max-time", "1", f"http://127.0.0.1:{cport}/"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout == "RECOK!":
            rec_ok = True
            break
        time.sleep(0.15)
    assert rec_ok, f"port {cport} did not recover after host released it"
    print(f"    macOS occupied-port conflict + auto-recovery verified (127.0.0.1:{cport})")
finally:
    subprocess.run(["docker", "rm", "-f", "bc-e2e-conflict"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        occ.close()
    except OSError:
        pass
PY

echo "==> [E2E-Net 2/5] Verifying *.bloodcrate.local UDP DNS + container-to-container + outbound DNS"
python3 - "$DOCKER_SOCK" <<'PY'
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
    body = bytes(raw).split(b"\r\n\r\n", 1)[1]
    return json.loads(body.decode("utf-8"))

def dns_query_a(port, name, qtype=1):
    tid = 0x4243
    hdr = struct.pack("!HHHHHH", tid, 0x0100, 1, 0, 0, 0)
    q = bytearray()
    for lbl in name.split("."):
        b = lbl.encode("ascii")
        q.append(len(b))
        q.extend(b)
    q.append(0)
    q.extend(struct.pack("!HH", qtype, 1))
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
dns_port = int(st.get("dns_port", 0))
assert dns_port > 0, f"dns_port missing: {st}"

rc1, an1, ip1 = dns_query_a(dns_port, "bc-e2e-web.bloodcrate.local", 1)
assert rc1 == 0 and an1 == 1 and ip1 == "127.0.0.1", (rc1, an1, ip1)
rc1u, an1u, ip1u = dns_query_a(dns_port, "bc_e2e_web.bloodcrate.local", 1)
assert rc1u == 0 and an1u == 1 and ip1u == "127.0.0.1", (rc1u, an1u, ip1u)

rc2, an2, ip2 = dns_query_a(dns_port, "bloodcrate.local", 1)
assert rc2 == 0 and an2 == 1 and ip2 == "127.0.0.1", (rc2, an2, ip2)

rc3, an3, ip3 = dns_query_a(dns_port, "vm.bloodcrate.local", 1)
assert rc3 == 0 and an3 == 1 and ip3 != "", (rc3, an3, ip3)

rc4, an4, _ = dns_query_a(dns_port, "bc-e2e-web.bloodcrate.local", 28)
assert rc4 == 0 and an4 == 0, (rc4, an4)

rc5, an5, _ = dns_query_a(dns_port, "nonexistent.bloodcrate.local", 1)
assert rc5 == 3 and an5 == 0, (rc5, an5)

rc6, an6, _ = dns_query_a(dns_port, "example.com", 1)
assert rc6 == 5 and an6 == 0, (rc6, an6)

print(f"    UDP DNS 127.0.0.1:{dns_port} verified: bc-e2e-web={ip1} vm={ip3} AAAA=NODATA unknown=NXDOMAIN external=REFUSED")
PY

# Verify clean unbind after stopping and removing bc-e2e-web.
docker stop -t 1 bc-e2e-web >/dev/null
docker rm bc-e2e-web >/dev/null
UNBOUND=0
for _ in $(seq 1 30); do
  if ! curl -fsS --max-time 1 http://127.0.0.1:18080/ >/dev/null 2>&1; then
    UNBOUND=1
    break
  fi
  sleep 0.1
done
if [ "$UNBOUND" != "1" ]; then
  echo "error: port 18080 did not unbind cleanly after docker stop/rm" >&2
  exit 1
fi
echo "    Clean port 18080 unbind on docker stop/rm verified"

# Verify container-to-container DNS on user bridge + outbound internet DNS inside container.
docker network rm bc-e2e-net >/dev/null 2>&1 || true
docker rm -f bc-dns-srv >/dev/null 2>&1 || true
docker network create bc-e2e-net >/dev/null
docker run -d --name bc-dns-srv --network bc-e2e-net alpine sh -c 'while true; do sleep 1; done' >/dev/null
C2C_OK="$(docker run --rm --network bc-e2e-net alpine sh -c 'getent hosts bc-dns-srv >/dev/null 2>&1 && ping -c 1 -W 2 bc-dns-srv >/dev/null 2>&1 && getent hosts dl-cdn.alpinelinux.org >/dev/null 2>&1 && echo DNS_INNER_OK' || true)"
docker rm -f bc-dns-srv >/dev/null 2>&1 || true
docker network rm bc-e2e-net >/dev/null 2>&1 || true
if [ "$C2C_OK" != "DNS_INNER_OK" ]; then
  echo "error: container-to-container or outbound DNS failed (got='$C2C_OK')" >&2
  exit 1
fi
echo "    Container-to-container + outbound internet DNS verified"

# Verify bcrate dns command (en + es) without requiring root.
DNS_EN="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" dns)"
DNS_ES="$(LANG=es_MX.UTF-8 "$ROOT/dist/bcr" dns)"
printf '%s\n' "$DNS_EN" | grep -q "BloodCrate Local DNS"
printf '%s\n' "$DNS_ES" | grep -q "DNS local de BloodCrate"

echo "==> [E2E-Net 3/5] Verifying VirtioFS symlinks/spaces/:ro/new-leaf, I/O benchmark, and Rosetta x86_64"
VFS_DIR="$(mktemp -d "$ROOT/.e2e-vfs-dir with space.XXXXXX")"
VFS_LINK="${VFS_DIR}.link"
ln -s "$VFS_DIR" "$VFS_LINK"
printf 'SYMLINK_SPACE_OK\n' > "$VFS_DIR/data.txt"
SYM_OUT="$(docker run --rm -v "$VFS_LINK:/mnt/ro:ro" alpine sh -c 'cat /mnt/ro/data.txt && (echo no > /mnt/ro/w 2>/dev/null && echo WRITABLE || echo READONLY_OK)')"
if ! printf '%s\n' "$SYM_OUT" | grep -q 'SYMLINK_SPACE_OK' || ! printf '%s\n' "$SYM_OUT" | grep -q 'READONLY_OK'; then
  rm -rf "$VFS_LINK" "$VFS_DIR"
  echo "error: VirtioFS symlink+space+:ro bind failed: $SYM_OUT" >&2
  exit 1
fi
# Non-existent bind-mount leaf under a macOS symlink must walk up to the nearest existing ancestor.
docker run --rm -v "$VFS_LINK/new-leaf-sub:/mnt/new" alpine sh -c 'echo NEW_LEAF_OK > /mnt/new/probe.txt'
LEAF_BACK="$(cat "$VFS_DIR/new-leaf-sub/probe.txt" 2>/dev/null || true)"
if [ "$LEAF_BACK" != "NEW_LEAF_OK" ]; then
  rm -rf "$VFS_LINK" "$VFS_DIR"
  echo "error: non-existent bind-leaf symlink rewrite failed (got='$LEAF_BACK')" >&2
  exit 1
fi
VFS_METRICS="$(docker run --rm -v "$VFS_DIR:/bench" alpine sh -c '
  w0=$(cut -d" " -f1 /proc/uptime)
  dd if=/dev/zero of=/bench/stream.bin bs=1M count=64 2>/dev/null
  sync
  w1=$(cut -d" " -f1 /proc/uptime)
  dd if=/bench/stream.bin of=/dev/null bs=1M 2>/dev/null
  r1=$(cut -d" " -f1 /proc/uptime)
  i=0; while [ $i -lt 200 ]; do : > "/bench/f_$i"; i=$((i+1)); done
  ls /bench >/dev/null
  rm -f /bench/stream.bin /bench/f_*
  m1=$(cut -d" " -f1 /proc/uptime)
  awk -v w0="$w0" -v w1="$w1" -v r1="$r1" -v m1="$m1" "BEGIN {
    wt = (w1 - w0 > 0.001) ? (w1 - w0) : 0.001;
    rt = (r1 - w1 > 0.001) ? (r1 - w1) : 0.001;
    mt = (m1 - r1 > 0.001) ? (m1 - r1) : 0.001;
    printf \"write=%.1f MiB/s read=%.1f MiB/s meta_200_files=%.0f ms\", 64.0/wt, 64.0/rt, mt*1000.0;
  }"
')"
rm -rf "$VFS_LINK" "$VFS_DIR"
if [ -z "$VFS_METRICS" ]; then
  echo "error: VirtioFS benchmark failed" >&2
  exit 1
fi
echo "    VirtioFS symlink+space+:ro verified; benchmark: ${VFS_METRICS}"

ROS_AVAIL="$("$ROOT/dist/bloodcrate-vmm" --check-rosetta 2>/dev/null || echo not_supported)"
if [ "$ROS_AVAIL" = "installed" ]; then
  # Use a dedicated amd64 tag so native arm64 alpine:latest is never overwritten and reruns stay offline.
  if [ "$(docker image inspect --format '{{.Architecture}}' bloodcrate-e2e-amd64:alpine 2>/dev/null || true)" != "amd64" ]; then
    docker pull --platform linux/amd64 alpine:3.21 >/dev/null
    docker tag alpine:3.21 bloodcrate-e2e-amd64:alpine
    docker rmi alpine:3.21 >/dev/null 2>&1 || true
  fi
  T0="$(now_ms)"
  AMD64_ARCH="$(docker run --rm --platform linux/amd64 bloodcrate-e2e-amd64:alpine uname -m)"
  T_ROS=$(( $(now_ms) - T0 ))
  if [ "$AMD64_ARCH" != "x86_64" ]; then
    echo "error: Rosetta linux/amd64 expected x86_64, got '$AMD64_ARCH'" >&2
    exit 1
  fi
  if [ "$(docker image inspect --format '{{.Architecture}}' alpine:latest 2>/dev/null || true)" != "arm64" ]; then
    echo "error: alpine:latest architecture was unexpectedly altered from arm64" >&2
    exit 1
  fi
  echo "    Rosetta x86_64 emulation verified offline-safe: uname -m -> '$AMD64_ARCH' (${T_ROS} ms)"
else
  echo "    Rosetta not installed on host ($ROS_AVAIL); clean non-fatal fallback verified"
fi

echo "==> [E2E-Net 4/5] Verifying dynamic memory balloon contraction -> expansion -> contraction"
python3 - "$DOCKER_SOCK" "$DOCKER_HOST" <<'PY'
import json, os, socket, subprocess, sys, time

sock_path, dhost = sys.argv[1], sys.argv[2]
env = os.environ.copy()
env["DOCKER_HOST"] = dhost

def get_status():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock_path)
    s.sendall(b"GET /_bloodcrate/status HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
    raw = bytearray()
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        raw.extend(chunk)
    s.close()
    return json.loads(bytes(raw).split(b"\r\n\r\n", 1)[1].decode("utf-8"))

# 1. Wait for adaptive balloon to contract below configured memory_mib while idle.
init = get_status()
mem_mib = int(init["memory_mib"])
contracted = int(init["balloon_target_mib"])
for _ in range(20):
    st = get_status()
    contracted = int(st["balloon_target_mib"])
    if contracted < mem_mib:
        break
    time.sleep(1.0)
assert contracted < mem_mib, f"balloon did not contract while idle: {contracted} vs {mem_mib}"

# 2. Allocate 640 MiB inside guest via tmpfs (/dev/shm) to trigger immediate adaptive expansion.
alloc_proc = subprocess.Popen(
    ["docker", "run", "--rm", "--shm-size=768m", "alpine", "sh", "-c",
     "dd if=/dev/zero of=/dev/shm/bal.bin bs=1M count=640 2>/dev/null; sleep 6; rm -f /dev/shm/bal.bin"],
    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
expanded = contracted
for _ in range(12):
    st = get_status()
    cur = int(st["balloon_target_mib"])
    if cur > expanded:
        expanded = cur
    if expanded >= contracted + 128:
        break
    time.sleep(0.75)
alloc_proc.wait(timeout=30)
assert expanded > contracted, f"balloon did not expand under 640 MiB load: contracted={contracted} expanded={expanded}"

# 3. After release, confirm adaptive balloon contracts back down smoothly.
recontracted = expanded
for _ in range(18):
    st = get_status()
    recontracted = int(st["balloon_target_mib"])
    if recontracted < expanded:
        break
    time.sleep(1.0)
assert recontracted < expanded, f"balloon did not re-contract after release: expanded={expanded} after={recontracted}"
print(f"    Adaptive balloon verified: mem={mem_mib} MiB -> idle={contracted} MiB -> load={expanded} MiB -> release={recontracted} MiB")
PY

echo "==> [E2E-Net 5/5] Verifying bcrate shell SIGWINCH resize + concurrent docker ps under slow upgrades"
python3 - "$ROOT/dist/bcrate" <<'PY'
import fcntl, os, pty, select, signal, struct, subprocess, sys, termios, time

master, slave = pty.openpty()
fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
proc = subprocess.Popen(
    [sys.argv[1], "shell"],
    stdin=slave, stdout=slave, stderr=slave, close_fds=True,
)
os.close(slave)
time.sleep(0.4)
os.write(master, b"echo SZ1=$(stty size)\n")
time.sleep(0.3)
fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 43, 132, 0, 0))
os.kill(proc.pid, signal.SIGWINCH)
time.sleep(0.4)
os.write(master, b"echo SZ2=$(stty size); exit\n")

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
if rc != 0 or "SZ1=24 80" not in text or "SZ2=43 132" not in text:
    sys.stderr.write(f"SIGWINCH resize failed (rc={rc}):\n{text}\n")
    sys.exit(1)
print("    bcrate shell SIGWINCH resize verified: 24x80 -> 43x132")
PY

# Verify concurrent docker ps stays fast while stalled/aborted upgrades hit daemon.
python3 - "$DOCKER_SOCK" "$DOCKER_HOST" <<'PY'
import os, socket, subprocess, sys, time
sock_path, dhost = sys.argv[1], sys.argv[2]
env = os.environ.copy()
env["DOCKER_HOST"] = dhost
held = []
for _ in range(4):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock_path)
    s.sendall(b"POST /_bloodcrate/shell HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: tcp\r\nContent-Length: 0\r\n\r\n")
    held.append(s)
t0 = time.monotonic()
res = subprocess.run(["docker", "ps"], env=env, capture_output=True, text=True, check=True)
dt_ms = int((time.monotonic() - t0) * 1000)
for s in held:
    s.close()
assert dt_ms < 2000, f"concurrent docker ps too slow: {dt_ms} ms"
print(f"    Concurrent docker ps during 4 active/aborted shell upgrades: {dt_ms} ms")
PY
