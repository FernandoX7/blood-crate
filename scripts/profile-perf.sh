#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

DAEMON_PID_FILE="$HOME/.bloodcrate/run/daemon.pid"
VMM_PID_FILE="$HOME/.bloodcrate/run/vmm.pid"
GUI_PID=""
STARTED_RUNTIME=0

cleanup() {
  if [ -n "$GUI_PID" ] && kill -0 "$GUI_PID" 2>/dev/null; then
    kill -TERM "$GUI_PID" 2>/dev/null || true
    wait "$GUI_PID" 2>/dev/null || true
  fi
  if [ "$STARTED_RUNTIME" = "1" ] && [ -x "$ROOT/dist/bcrate" ]; then
    "$ROOT/dist/bcrate" stop >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

echo "==> [Perf 1/4] Running blood bench (-O3) across wire, core, l10n, daemon, and gui hot paths"
blood bench --samples 10 pkg/wire/ pkg/core/ pkg/l10n/ app/daemon/ app/gui/

echo "==> [Perf 2/4] Ensuring release binaries are built and codesigned"
mkdir -p "$ROOT/dist"
blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o "$ROOT/dist/bloodcrate-vmm"
./scripts/codesign-vmm.sh "$ROOT/dist/bloodcrate-vmm" >/dev/null
blood build --release --opt 3 --lto thin bloodcrate_daemon.main -o "$ROOT/dist/bloodcrate-daemon"
blood build --release --opt 3 --lto thin bloodcrate_cli.main -o "$ROOT/dist/bcrate"
ln -sf bcrate "$ROOT/dist/bcr"
blood build --release --opt 3 --lto thin bloodcrate_gui.main -o "$ROOT/dist/bloodcrate-gui"

echo "==> [Perf 3/4] Measuring cold boot (<= 250 ms), AF_VSOCK p99 RTT (<= 150 us), and idle VMM footprint (<= 10 MiB)"
"$ROOT/scripts/run-spike-proofs.sh"

echo "==> [Perf 4/4] Measuring steady-state idle CPU (< 1%), FD stability, and memory across daemon + vmm + gui"
"$ROOT/dist/bcrate" stop >/dev/null 2>&1 || true
"$ROOT/dist/bcrate" start >/dev/null
STARTED_RUNTIME=1

DAEMON_PID="$(tr -d ' \n' < "$DAEMON_PID_FILE")"
VMM_PID="$(tr -d ' \n' < "$VMM_PID_FILE")"

"$ROOT/dist/bloodcrate-gui" --theme dark >/dev/null 2>&1 &
GUI_PID=$!

python3 - "$HOME/.bloodcrate/run/docker.sock" "$DAEMON_PID" "$VMM_PID" "$GUI_PID" <<'PY'
import json
import re
import socket
import subprocess
import sys
import time

sock_path = sys.argv[1]
pids = {
    "bloodcrate-daemon": int(sys.argv[2]),
    "bloodcrate-vmm": int(sys.argv[3]),
    "bloodcrate-gui": int(sys.argv[4]),
}

def fetch_balloon_mib() -> int:
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(2.0)
        s.connect(sock_path)
        s.sendall(b"GET /_bloodcrate/status HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        raw = b""
        while True:
            c = s.recv(4096)
            if not c:
                break
            raw += c
        s.close()
        return int(json.loads(raw.split(b"\r\n\r\n", 1)[1]).get("balloon_target_mib", -1))
    except Exception:
        return -1

# Wait until adaptive balloon contraction stabilizes (three consecutive unchanged samples).
last_b = -2
stable = 0
for _ in range(15):
    time.sleep(2.0)
    cur_b = fetch_balloon_mib()
    if cur_b > 0 and cur_b == last_b:
        stable += 1
        if stable >= 3:
            break
    else:
        stable = 0
        last_b = cur_b

def sample_proc(pid: int) -> tuple[float, int, float]:
    out = subprocess.check_output(["ps", "-o", "cputime=", "-p", str(pid)], text=True).strip()
    parts = out.split(":")
    if len(parts) == 2:
        cpu_s = int(parts[0]) * 60.0 + float(parts[1])
    elif len(parts) == 3:
        cpu_s = int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2])
    else:
        cpu_s = float(parts[0])
    lsof_out = subprocess.check_output(["lsof", "-n", "-P", "-a", "-d", "0-99999", "-p", str(pid)], text=True)
    fd_count = max(0, len(lsof_out.splitlines()) - 1)
    fp_out = subprocess.run(["footprint", "-p", str(pid), "-f", "bytes", "--noCategories"], capture_output=True, text=True)
    m = re.search(r"Footprint:\s+(\d+)", fp_out.stdout)
    fp_mib = (int(m.group(1)) / (1024.0 * 1024.0)) if m else 0.0
    return cpu_s, fd_count, fp_mib

def vmm_live_heap_mib(pid: int) -> float:
    out = subprocess.run(["vmmap", "-summary", str(pid)], capture_output=True, text=True).stdout
    # Columns: ZONE VIRTUAL RESIDENT DIRTY SWAPPED ALLOCATION_COUNT BYTES_ALLOCATED ...
    m = re.search(
        r"^DefaultMallocZone_\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\d+\s+([0-9.]+)([BKMG]?)\b",
        out,
        re.MULTILINE,
    )
    if not m:
        return -1.0
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "K":
        return val / 1024.0
    if unit == "G":
        return val * 1024.0
    if unit == "M":
        return val
    return val / (1024.0 * 1024.0)

t0 = time.monotonic()
s0 = {name: sample_proc(pid) for name, pid in pids.items()}
time.sleep(8.0)
t1 = time.monotonic()
s1 = {name: sample_proc(pid) for name, pid in pids.items()}
dt = t1 - t0

failed = False
for name, pid in pids.items():
    c0, f0, m0 = s0[name]
    c1, f1, m1 = s1[name]
    cpu_pct = 100.0 * max(0.0, c1 - c0) / dt
    fd_delta = f1 - f0
    extra = ""
    if name == "bloodcrate-vmm":
        heap_mib = vmm_live_heap_mib(pid)
        if heap_mib < 0.0:
            print("  FAIL: could not parse DefaultMallocZone live heap from vmmap -summary", file=sys.stderr)
            failed = True
        else:
            extra = f" live_heap={heap_mib:.2f} MiB"
            if heap_mib > 10.0:
                print(f"  FAIL: bloodcrate-vmm live heap {heap_mib:.2f} MiB > 10.0 MiB", file=sys.stderr)
                failed = True
        if m1 <= 0.0 or m1 > 10.0:
            print(f"  FAIL: bloodcrate-vmm host phys_footprint {m1:.2f} MiB > 10.0 MiB", file=sys.stderr)
            failed = True
    print(f"  [idle] {name:18s} pid={pid} idle_cpu={cpu_pct:.2f}% fds={f0}->{f1} (delta={fd_delta:+d}) footprint={m1:.2f} MiB{extra}")
    if cpu_pct >= 1.0:
        print(f"  FAIL: {name} idle CPU {cpu_pct:.2f}% >= 1.0%", file=sys.stderr)
        failed = True
    if fd_delta > 0:
        print(f"  FAIL: {name} leaked {fd_delta} FDs during steady-state idle", file=sys.stderr)
        failed = True

if failed:
    sys.exit(1)
print("Steady-state idle CPU (< 1%), VMM host footprint (<= 10 MiB), and zero FD leak budgets PASSED.")
PY
