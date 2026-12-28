# app/guest_init: Static Musl ARM64 Linux PID 1 Guide

Static `aarch64-unknown-linux-musl` PID 1 binary (`bloodcrate_guest_init.main`).

- Cross-compile via `./scripts/vm/build-guest-initramfs.sh` (`BLOOD_MUSL_SYSROOT`, `--release --opt z --target aarch64-unknown-linux-musl`).
- Mount `/proc`, `/sys`, `/dev`, `/tmp`, load the 21 boot `.ko` modules (including `rng-core.ko`, `virtio-rng.ko`, `af_packet.ko`, and `binfmt_misc.ko`), mount persistent ext4 `/dev/vda` via `switch_root`, mount VirtioFS (`MS_NOATIME | MS_NODIRATIME`), bring up VirtioNet (with built-in `AF_PACKET` DHCPv4 fallback) + `containerd`/`dockerd` (or `sshd` in machine mode), bind `AF_VSOCK` ports `5000`..`5005`, and emit `BLOODCRATE_GUEST_READY`.
- Serve all `pkg/wire` RPC + clock sync, Docker Unix-socket relay, `SIGWINCH`-aware PTY shell (`BSH1`), guest TCP port forwarding (`BFW1`), direct exec (`BEX1`), and host-service tunneling (`SSH_AUTH_SOCK` + clipboard) over non-blocking `std.sys.Poll`, cleanly stopping daemons and remounting `/` read-only before `poweroff()`.
- Keep zero HTTP/DNS dependencies and never commit binary initramfs or kernel outputs.
- Load [linux-musl-guest](../../.agents/skills/linux-musl-guest/SKILL.md) before editing.
