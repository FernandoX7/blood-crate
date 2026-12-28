# app/guest_init: Static Musl ARM64 Linux PID 1 Guide

Static `aarch64-unknown-linux-musl` PID 1 binary (`bloodcrate_guest_init.main`).

- Cross-compile via `./scripts/vm/build-guest-initramfs.sh` (`BLOOD_MUSL_SYSROOT`, `--release --opt z --target aarch64-unknown-linux-musl`).
- Mount `/proc`, `/sys`, `/dev`, `/tmp`, load the 6 virtio/vsock/fuse/balloon `.ko` modules in dependency order, mount VirtioFS (`bloodcrate` -> `/mnt/host`), bind `AF_VSOCK` port `5000`, and emit `BLOODCRATE_GUEST_READY`.
- Serve all `pkg/wire` RPC requests over non-blocking `std.sys.Poll`.
- Keep zero HTTP/DNS dependencies and never commit binary initramfs or kernel outputs.
- Load [linux-musl-guest](../../.agents/skills/linux-musl-guest/SKILL.md) before editing.
