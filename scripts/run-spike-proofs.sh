#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CACHE_ROOT="${BLOODCRATE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/bloodcrate}"
KERNEL_IMG="$CACHE_ROOT/kernel/Image"
GUEST_DIR="$CACHE_ROOT/guest"
INITRD="$GUEST_DIR/initramfs.cpio.gz"
VMM_BIN="$ROOT/dist/bloodcrate-vmm"

echo "==> [Spike Proof 1/4] Build & sign macOS VMM binary"
cd "$ROOT"
mkdir -p "$ROOT/dist"
blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o "$VMM_BIN"
"$ROOT/scripts/codesign-vmm.sh" "$VMM_BIN"

echo "==> [Spike Proof 2/4] Cross-compile static musl guest_init + pack initramfs"
"$ROOT/scripts/vm/build-guest-initramfs.sh" "$GUEST_DIR"

echo "==> [Spike Proof 3/4] Run Unix-socket pkg/http 101 hijack & Poll relay stress tests"
blood test app/daemon/

echo "==> [Spike Proof 4/4] Boot ARM64 Linux VM + vsock + VirtioFS + Memory Balloon proof"
RUN_TMP="$(mktemp -d)"
VMM_PID=""
cleanup() {
  if [ -n "$VMM_PID" ]; then
    kill "$VMM_PID" 2>/dev/null || true
    wait "$VMM_PID" 2>/dev/null || true
  fi
  rm -rf "$RUN_TMP"
}
trap cleanup EXIT
SHARE_DIR="$RUN_TMP/share"
CKPT_DIR="$RUN_TMP/ckpt"
VMM_LOG="$RUN_TMP/vmm.log"
mkdir -p "$SHARE_DIR" "$CKPT_DIR"

NONCE="bloodcrate-virtiofs-ok-$(date +%s)"
printf '%s\n' "$NONCE" > "$SHARE_DIR/probe.txt"

# Snapshot existing Virtualization.VirtualMachine XPC PIDs so we isolate ours cleanly.
ps -axo pid,comm | awk '/Virtualization\.VirtualMachine/ {print $1}' > "$RUN_TMP/vz_before.txt"

"$VMM_BIN" \
  --kernel "$KERNEL_IMG" \
  --initrd "$INITRD" \
  --cmdline "console=hvc0 rdinit=/init quiet init_on_alloc=0" \
  --share-dir "$SHARE_DIR" \
  --share-tag bloodcrate \
  --cpus 2 \
  --memory-mib 1024 \
  --balloon-min-mib 256 \
  --balloon-target-mib 256 \
  --alloc-mb 512 \
  --balloon-wait-ms 4000 \
  --checkpoint-dir "$CKPT_DIR" \
  --spike-proof > "$VMM_LOG" 2>&1 &
VMM_PID=$!

VZ_PID=""

find_vz_pid() {
  ps -axo pid,comm | awk '/Virtualization\.VirtualMachine/ {print $1}' > "$RUN_TMP/vz_now.txt"
  VZ_PID="$(python3 - "$RUN_TMP/vz_before.txt" "$RUN_TMP/vz_now.txt" <<'PY'
import pathlib, sys
before = {line.strip() for line in pathlib.Path(sys.argv[1]).read_text().splitlines() if line.strip()}
now = [line.strip() for line in pathlib.Path(sys.argv[2]).read_text().splitlines() if line.strip()]
added = [p for p in now if p not in before]
if added:
    print(added[-1])
PY
  )"
}

parse_kib() {
  python3 - "$1" <<'PY'
import sys
s = sys.argv[1].strip()
if s.endswith("G"):
    print(int(float(s[:-1]) * 1024 * 1024))
elif s.endswith("M"):
    print(int(float(s[:-1]) * 1024))
elif s.endswith("K"):
    print(int(float(s[:-1])))
elif s.endswith("B"):
    print(int(float(s[:-1]) / 1024))
else:
    print(0)
PY
}

measure_stage() {
  local stage="$1"
  local ready="$CKPT_DIR/${stage}.ready"
  local ack="$CKPT_DIR/${stage}.ack"
  local waited=0
  while [ ! -f "$ready" ]; do
    if ! kill -0 "$VMM_PID" 2>/dev/null; then
      echo "[spike-proof] VMM exited early before stage $stage" >&2
      cat "$VMM_LOG" >&2
      exit 1
    fi
    sleep 0.05
    waited=$((waited + 1))
    if [ "$waited" -gt 400 ]; then
      echo "[spike-proof] timed out waiting for stage $stage" >&2
      kill "$VMM_PID" 2>/dev/null || true
      cat "$VMM_LOG" >&2
      exit 1
    fi
  done

  if [ -z "$VZ_PID" ]; then
    find_vz_pid
  fi
  local vmm_pid
  vmm_pid="$(tr -d ' \n' < "$ready")"

  local vmm_fp
  vmm_fp="$(footprint -p "$vmm_pid" -f bytes --noCategories 2>&1 | awk '/Footprint:/ {for(i=1;i<=NF;i++) if($i=="Footprint:") {print $(i+1); exit}}')"

  local vz_fp="0"
  local vz_rsdnt="0K"
  local vz_dirty="0K"
  local vz_dirty_kib="0"
  if [ -n "$VZ_PID" ]; then
    vz_fp="$(footprint -p "$VZ_PID" -f bytes --noCategories 2>&1 | awk '/Footprint:/ {for(i=1;i<=NF;i++) if($i=="Footprint:") {print $(i+1); exit}}')"
    local vm_line
    vm_line="$(vmmap -summary "$VZ_PID" 2>/dev/null | awk '/App-Specific Tag 1/ {print $4, $5, $6; exit}')"
    vz_rsdnt="$(printf '%s\n' "$vm_line" | awk '{print $2}')"
    vz_dirty="$(printf '%s\n' "$vm_line" | awk '{print $3}')"
    vz_dirty_kib="$(parse_kib "${vz_dirty:-0K}")"
  fi

  echo "[memory:$stage] vmm_pid=$vmm_pid vmm_footprint_bytes=${vmm_fp:-0} vz_pid=${VZ_PID:-none} vz_footprint_bytes=${vz_fp:-0} vz_ram_rsdnt=${vz_rsdnt:-0K} vz_ram_dirty=${vz_dirty:-0K} (${vz_dirty_kib} KiB)"
  printf '%s %s %s\n' "${vz_fp:-0}" "${vz_dirty_kib:-0}" "${vmm_fp:-0}" > "$RUN_TMP/mem_${stage}.txt"
  touch "$ack"
}

measure_stage baseline
measure_stage allocated
measure_stage reclaimed

if wait "$VMM_PID"; then
  VMM_RC=0
else
  VMM_RC=$?
fi
VMM_PID=""
cat "$VMM_LOG"
if [ "$VMM_RC" -ne 0 ]; then
  echo "[spike-proof] VMM exited with code $VMM_RC" >&2
  exit "$VMM_RC"
fi

if ! grep -q "content=$NONCE" "$VMM_LOG"; then
  echo "[spike-proof] VirtioFS nonce verification failed" >&2
  exit 1
fi
if ! grep -q "METRIC spike_proof=ok" "$VMM_LOG"; then
  echo "[spike-proof] missing METRIC spike_proof=ok" >&2
  exit 1
fi

read -r FP_BASE DIRTY_BASE VMM_FP_BASE < "$RUN_TMP/mem_baseline.txt"
read -r FP_ALLOC DIRTY_ALLOC VMM_FP_ALLOC < "$RUN_TMP/mem_allocated.txt"
read -r FP_RECLAIM DIRTY_RECLAIM VMM_FP_RECLAIM < "$RUN_TMP/mem_reclaimed.txt"

BOOT_MS="$(sed -nE 's/^METRIC boot_ms=([0-9]+).*/\1/p' "$VMM_LOG" | head -n 1)"
VSOCK_P99_US="$(sed -nE 's/^METRIC vsock_rtt_us .* p99=([0-9]+).*/\1/p' "$VMM_LOG" | head -n 1)"

echo "[spike-proof] summary: boot_ms=${BOOT_MS:-unknown} vsock_p99_us=${VSOCK_P99_US:-unknown} vmm_fp_bytes base=$VMM_FP_BASE reclaim=$VMM_FP_RECLAIM | vz_footprint_bytes base=$FP_BASE alloc=$FP_ALLOC reclaim=$FP_RECLAIM | vz_ram_dirty_kib base=$DIRTY_BASE alloc=$DIRTY_ALLOC reclaim=$DIRTY_RECLAIM"

if [ -z "$BOOT_MS" ] || [ "$BOOT_MS" -gt 250 ]; then
  echo "[spike-proof] cold boot exceeded 250 ms budget: boot_ms=${BOOT_MS:-missing}" >&2
  exit 1
fi
if [ -z "$VSOCK_P99_US" ] || [ "$VSOCK_P99_US" -gt 150 ]; then
  echo "[spike-proof] AF_VSOCK p99 RTT exceeded 150 us budget: p99=${VSOCK_P99_US:-missing} us" >&2
  exit 1
fi
if [ "$VMM_FP_BASE" -le 0 ] || [ "$VMM_FP_BASE" -gt 10485760 ] || [ "$VMM_FP_RECLAIM" -le 0 ] || [ "$VMM_FP_RECLAIM" -gt 10485760 ]; then
  echo "[spike-proof] bloodcrate-vmm host footprint exceeded 10 MiB budget: base=$VMM_FP_BASE reclaim=$VMM_FP_RECLAIM" >&2
  exit 1
fi
if [ "$FP_ALLOC" -le "$FP_BASE" ]; then
  echo "[spike-proof] expected VZ phys_footprint to grow on guest allocation" >&2
  exit 1
fi
if [ "$DIRTY_ALLOC" -le "$DIRTY_BASE" ] || [ "$DIRTY_RECLAIM" -ge "$DIRTY_ALLOC" ]; then
  echo "[spike-proof] expected VZ guest RAM dirty pages to grow on alloc and shrink on balloon reclaim" >&2
  exit 1
fi
RECLAIMED_KIB=$((DIRTY_ALLOC - DIRTY_RECLAIM))
if [ "$RECLAIMED_KIB" -lt 262144 ]; then
  echo "[spike-proof] expected >= 256 MiB dirty guest RAM reclaimed, got ${RECLAIMED_KIB} KiB" >&2
  exit 1
fi

echo "All 4 end-to-end spike proofs PASSED (boot=${BOOT_MS} ms, vsock_p99=${VSOCK_P99_US} us, reclaimed ${RECLAIMED_KIB} KiB dirty guest RAM)."
