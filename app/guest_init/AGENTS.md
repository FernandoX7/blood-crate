# app/guest_init: Static Musl ARM64 Linux PID 1 Guide

Static `aarch64-unknown-linux-musl` PID 1 binary (`bloodcrate_guest_init.main`).

- Cross-compile via `./scripts/vm/build-guest-initramfs.sh` (`BLOOD_MUSL_SYSROOT`, `--release --opt z --target aarch64-unknown-linux-musl`).
- Mount `/proc`, `/sys`, `/dev`, `/tmp`, load the 19 boot `.ko` modules (starting with `rng-core.ko` and `virtio-rng.ko` for instant hardware CRNG init), mount persistent ext4 `/dev/vda` via `switch_root`, bring up VirtioNet + `containerd`/`dockerd`, bind `AF_VSOCK` ports `5000`/`5001`/`5002`, and emit `BLOODCRATE_GUEST_READY`.
- Serve all `pkg/wire` RPC, Docker Unix-socket relay, and PTY shell streams over non-blocking `std.sys.Poll`, cleanly stopping daemons and remounting `/` read-only before `poweroff()`.
- Keep zero HTTP/DNS dependencies and never commit binary initramfs or kernel outputs.
- Load [linux-musl-guest](../../.agents/skills/linux-musl-guest/SKILL.md) before editing.
