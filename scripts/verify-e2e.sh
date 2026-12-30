#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
DOCKER_SOCK="$HOME/.bloodcrate/run/docker.sock"
VMM_PID_FILE="$HOME/.bloodcrate/run/vmm.pid"
WORK_DIR=""
BUILD_DIR=""
DOCKER_CFG_DIR=""

now_ms() {
  python3 -c 'import time; print(int(time.monotonic() * 1000))'
}

cleanup() {
  if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
    rm -rf "$WORK_DIR"
  fi
  if [ -n "$BUILD_DIR" ] && [ -d "$BUILD_DIR" ]; then
    rm -rf "$BUILD_DIR"
  fi
  if [ -n "$DOCKER_CFG_DIR" ] && [ -d "$DOCKER_CFG_DIR" ]; then
    rm -rf "$DOCKER_CFG_DIR"
  fi
  if [ -x "$ROOT/dist/bcrate" ]; then
    "$ROOT/dist/bcrate" stop >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

if ! command -v docker >/dev/null 2>&1; then
  echo "error: upstream docker CLI not found in PATH" >&2
  exit 1
fi

echo "==> [1/10] Ensuring release binaries and persistent rootfs image"
mkdir -p "$ROOT/dist"
if [ ! -x "$ROOT/dist/bloodcrate-vmm" ]; then
  blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o "$ROOT/dist/bloodcrate-vmm"
  ./scripts/codesign-vmm.sh "$ROOT/dist/bloodcrate-vmm"
fi
if [ ! -x "$ROOT/dist/bloodcrate-daemon" ]; then
  blood build --release --opt 3 --lto thin bloodcrate_daemon.main -o "$ROOT/dist/bloodcrate-daemon"
fi
if [ ! -x "$ROOT/dist/bcrate" ]; then
  blood build --release --opt 3 --lto thin bloodcrate_cli.main -o "$ROOT/dist/bcrate"
fi
ln -sf bcrate "$ROOT/dist/bcr"

if [ ! -f "$CACHE_ROOT/rootfs/rootfs.raw" ]; then
  ./scripts/vm/build-rootfs.sh
fi

"$ROOT/dist/bcrate" stop >/dev/null 2>&1 || true

echo "==> [2/10] Starting BloodCrate runtime via bcrate start"
T0="$(now_ms)"
LANG=en_US.UTF-8 "$ROOT/dist/bcrate" start
T_START=$(( $(now_ms) - T0 ))
echo "    measured bcrate start wall time: ${T_START} ms"

export DOCKER_HOST="unix://$DOCKER_SOCK"
DOCKER_CFG_DIR="$(mktemp -d /tmp/bc-docker-cfg.XXXXXX)"
export DOCKER_CONFIG="$DOCKER_CFG_DIR"

echo "==> [3/10] Verifying docker version and docker info"
docker version
docker info >/dev/null
if [ "$(docker image inspect --format '{{.Architecture}}' alpine:latest 2>/dev/null || true)" != "arm64" ]; then
  docker pull --platform linux/arm64 alpine:latest >/dev/null
fi

echo "==> [4/10] Verifying docker run --rm alpine echo hello"
T0="$(now_ms)"
HELLO_OUT="$(docker run --rm alpine echo hello)"
T_RUN=$(( $(now_ms) - T0 ))
if [ "$HELLO_OUT" != "hello" ]; then
  echo "error: expected 'hello', got '$HELLO_OUT'" >&2
  exit 1
fi
echo "    docker run --rm alpine echo hello -> '$HELLO_OUT' (${T_RUN} ms)"

echo "==> [5/10] Verifying interactive docker run --rm -it alpine sh (PTY 101 hijack)"
T0="$(now_ms)"
python3 - "$DOCKER_HOST" <<'PY'
import os, pty, select, subprocess, sys, time

env = os.environ.copy()
env["DOCKER_HOST"] = sys.argv[1]
master, slave = pty.openpty()
proc = subprocess.Popen(
    ["docker", "run", "--rm", "-it", "alpine", "sh"],
    stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True,
)
os.close(slave)
time.sleep(0.4)
os.write(master, b"echo INTERACTIVE_PTY_OK; uname -m; exit\n")
buf = bytearray()
deadline = time.monotonic() + 25.0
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
        while True:
            r2, _, _ = select.select([master], [], [], 0.05)
            if not r2:
                break
            try:
                chunk = os.read(master, 4096)
                if not chunk:
                    break
                buf.extend(chunk)
            except OSError:
                break
        break
os.close(master)
rc = proc.wait(timeout=5)
text = buf.decode("utf-8", errors="replace")
if rc != 0 or "INTERACTIVE_PTY_OK" not in text or "aarch64" not in text:
    sys.stderr.write(f"interactive PTY failed (rc={rc}):\n{text}\n")
    sys.exit(1)
PY
T_PTY=$(( $(now_ms) - T0 ))
echo "    interactive PTY session succeeded (${T_PTY} ms)"

echo "==> [6/10] Verifying docker build and running built image"
BUILD_DIR="$(mktemp -d "$ROOT/.e2e-build.XXXXXX")"
cat >"$BUILD_DIR/Dockerfile" <<'EOF'
FROM alpine:latest
RUN echo BUILT_LAYER_OK > /built.txt
CMD ["cat", "/built.txt"]
EOF
T0="$(now_ms)"
docker build -t bloodcrate-e2e:test "$BUILD_DIR"
T_BUILD=$(( $(now_ms) - T0 ))
BUILT_OUT="$(docker run --rm bloodcrate-e2e:test)"
if [ "$BUILT_OUT" != "BUILT_LAYER_OK" ]; then
  echo "error: expected 'BUILT_LAYER_OK', got '$BUILT_OUT'" >&2
  exit 1
fi
docker rmi bloodcrate-e2e:test >/dev/null
echo "    docker build + run verified (${T_BUILD} ms)"

echo "==> [7/10] Verifying VirtioFS host bind mount (-v)"
WORK_DIR="$(mktemp -d "$ROOT/.e2e-work.XXXXXX")"
printf 'FROM_HOST_VIRTIOFS\n' >"$WORK_DIR/in.txt"
T0="$(now_ms)"
BIND_OUT="$(docker run --rm -v "$WORK_DIR:/work" alpine sh -c 'cat /work/in.txt && echo FROM_GUEST_VIRTIOFS > /work/out.txt')"
T_BIND=$(( $(now_ms) - T0 ))
HOST_BACK="$(cat "$WORK_DIR/out.txt" 2>/dev/null || true)"
if [ "$BIND_OUT" != "FROM_HOST_VIRTIOFS" ] || [ "$HOST_BACK" != "FROM_GUEST_VIRTIOFS" ]; then
  echo "error: VirtioFS bind mismatch (container='$BIND_OUT', host='$HOST_BACK')" >&2
  exit 1
fi
echo "    VirtioFS read+write bind mount verified (${T_BIND} ms)"

echo "==> [8/10] Verifying container exec, logs, abort resilience, and VMM crash recovery"
docker rm -f bc-e2e-bg >/dev/null 2>&1 || true
docker run -d --name bc-e2e-bg alpine sh -c 'echo BG_LOG_OK; while true; do sleep 1; done' >/dev/null
EXEC_OUT="$(docker exec bc-e2e-bg echo EXEC_HIJACK_OK)"
LOGS_OUT="$(docker logs bc-e2e-bg)"
if [ "$EXEC_OUT" != "EXEC_HIJACK_OK" ] || ! printf '%s' "$LOGS_OUT" | grep -q 'BG_LOG_OK'; then
  echo "error: exec/logs mismatch (exec='$EXEC_OUT', logs='$LOGS_OUT')" >&2
  exit 1
fi
DAEMON_PID="$(tr -d ' \n' < "$HOME/.bloodcrate/run/daemon.pid")"
python3 - "$DOCKER_SOCK" "$DOCKER_HOST" "$DOCKER_CFG_DIR" "$DAEMON_PID" <<'PY'
import os, socket, subprocess, sys, time
sock, dhost, dcfg, dpid = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
env = os.environ.copy()
env["DOCKER_HOST"] = dhost
env["DOCKER_CONFIG"] = dcfg
fds0 = len(subprocess.run(["lsof", "-p", str(dpid)], capture_output=True, text=True).stdout.splitlines())
for _ in range(3):
    p = subprocess.Popen(["docker", "logs", "-f", "bc-e2e-bg"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.25)
    p.kill()
    p.wait()
for _ in range(20):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock)
    s.sendall(b"POST /_bloodcrate/shell HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: tcp\r\nContent-Length: 0\r\n\r\n")
    s.close()
time.sleep(1.5)
fds1 = len(subprocess.run(["lsof", "-p", str(dpid)], capture_output=True, text=True).stdout.splitlines())
cpu1 = float(subprocess.run(["ps", "-o", "%cpu=", "-p", str(dpid)], capture_output=True, text=True).stdout.strip())
if cpu1 > 10.0 or (fds1 - fds0) > 2:
    sys.stderr.write(f"abort resilience failed: fds {fds0}->{fds1}, cpu={cpu1}%\n")
    sys.exit(1)
PY
docker stop -t 1 bc-e2e-bg >/dev/null
docker rm bc-e2e-bg >/dev/null

OLD_VMM_PID="$(tr -d ' \n' < "$VMM_PID_FILE")"
echo "    simulating hypervisor crash: kill -9 $OLD_VMM_PID"
kill -9 "$OLD_VMM_PID"
T0="$(now_ms)"
RECOVERED=0
for _ in $(seq 1 120); do
  if [ -f "$VMM_PID_FILE" ]; then
    NEW_VMM_PID="$(tr -d ' \n' < "$VMM_PID_FILE" || true)"
    if [ -n "$NEW_VMM_PID" ] && [ "$NEW_VMM_PID" != "$OLD_VMM_PID" ]; then
      if docker run --rm alpine echo RECOVERED_OK >/dev/null 2>&1; then
        RECOVERED=1
        break
      fi
    fi
  fi
  sleep 0.25
done
T_RECOVER=$(( $(now_ms) - T0 ))
if [ "$RECOVERED" != "1" ]; then
  echo "error: daemon did not automatically recover VMM after kill -9" >&2
  exit 1
fi
echo "    VMM crash auto-recovery verified (old=$OLD_VMM_PID -> new=$NEW_VMM_PID in ${T_RECOVER} ms)"

echo "==> [9/10] Verifying bcrate/bcr en_US and es_MX localization + bcrate shell"
EN_STATUS="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" status)"
ES_STATUS="$(LANG=es_MX.UTF-8 "$ROOT/dist/bcr" status)"
EN_IMAGES="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" images)"
ES_IMAGES="$(LANG=es_MX.UTF-8 "$ROOT/dist/bcr" images)"
EN_PS="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" ps -a)"
ES_PS="$(LANG=es_MX.UTF-8 "$ROOT/dist/bcr" ps -a)"
EN_DOC="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" doctor)"
ES_DOC="$(LANG=es_MX.UTF-8 "$ROOT/dist/bcr" doctor)"
EN_VER="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" version)"
ES_VER="$(LANG=es_MX.UTF-8 "$ROOT/dist/bcr" version)"

printf '%s\n' "$EN_STATUS" | grep -q "BloodCrate Runtime Status"
printf '%s\n' "$ES_STATUS" | grep -q "Estado del entorno BloodCrate"
printf '%s\n' "$EN_IMAGES" | grep -q "alpine"
printf '%s\n' "$ES_IMAGES" | grep -q "REPOSITORIO"
printf '%s\n' "$EN_DOC" | grep -q "All diagnostics passed"
printf '%s\n' "$ES_DOC" | grep -q "Todos los diagnosticos pasaron"
printf '%s\n' "$EN_VER" | grep -q "Docker Engine API version"
printf '%s\n' "$ES_VER" | grep -q "Version de API Docker Engine"

python3 - "$ROOT/dist/bcrate" <<'PY'
import os, pty, select, subprocess, sys, time

master, slave = pty.openpty()
proc = subprocess.Popen(
    [sys.argv[1], "shell"],
    stdin=slave, stdout=slave, stderr=slave, close_fds=True,
)
os.close(slave)
time.sleep(0.3)
os.write(master, b"echo GUEST_SHELL_OK; exit\n")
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
if rc != 0 or "GUEST_SHELL_OK" not in text:
    sys.stderr.write(f"bcrate shell failed (rc={rc}):\n{text}\n")
    sys.exit(1)
PY
echo "    bcrate/bcr en_US + es_MX outputs and interactive VM shell verified"
PIPE_OUT="$(printf 'echo PIPE_SHELL_OK\n' | "$ROOT/dist/bcrate" shell)"
printf '%s\n' "$PIPE_OUT" | grep -q "PIPE_SHELL_OK"

"$ROOT/scripts/verify-e2e-net.sh"
"$ROOT/scripts/verify-e2e-machines.sh"
"$ROOT/scripts/verify-e2e-gui.sh"

echo "==> [10/10] Verifying SIGTERM teardown and clean bcrate stop"
DAEMON_PID="$(tr -d ' \n' < "$HOME/.bloodcrate/run/daemon.pid")"
VMM_PID="$(tr -d ' \n' < "$VMM_PID_FILE")"
kill -TERM "$DAEMON_PID"
TERM_OK=0
for _ in $(seq 1 50); do
  if ! kill -0 "$DAEMON_PID" 2>/dev/null && ! kill -0 "$VMM_PID" 2>/dev/null && [ ! -e "$DOCKER_SOCK" ]; then
    TERM_OK=1
    break
  fi
  sleep 0.1
done
if [ "$TERM_OK" != "1" ]; then
  echo "error: SIGTERM did not cleanly stop daemon and VMM" >&2
  exit 1
fi
LANG=en_US.UTF-8 "$ROOT/dist/bcrate" start >/dev/null
STOP_OUT="$(LANG=en_US.UTF-8 "$ROOT/dist/bcrate" stop)"
echo "$STOP_OUT"
printf '%s\n' "$STOP_OUT" | grep -q "BloodCrate stopped"

echo "=== E2E Summary ==="
echo "  bcrate start:        ${T_START} ms"
echo "  docker run (warm):   ${T_RUN} ms"
echo "  docker run -it PTY:  ${T_PTY} ms"
echo "  docker build:        ${T_BUILD} ms"
echo "  VirtioFS -v bind:    ${T_BIND} ms"
echo "  VMM crash recovery:  ${T_RECOVER} ms"
echo "All BloodCrate E2E checks passed."
