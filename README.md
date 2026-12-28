# BloodCrate

Lightweight, ultra-fast Linux VM runtime and Docker-compatible container engine for Apple Silicon macOS, built in **Blood 0.0.25** and Apple's `Virtualization.framework`.

## Architecture Overview

BloodCrate isolates its hypervisor, Linux guest PID 1, host Docker API daemon, and user CLI into separate OS processes and strictly separated Blood packages:

- **`app/vmm`**: Minimal hypervisor process (`com.apple.security.virtualization`), attaching an APFS sparse ext4 rootfs block device, `VZNATNetworkDeviceAttachment`, VirtioFS shares, optional Apple Silicon `VZLinuxRosettaDirectoryShare`, memory ballooning, and passing live `dup()`'d `AF_VSOCK` descriptors via `SCM_RIGHTS` without parsing HTTP or DNS traffic.
- **`app/guest_init`**: Static `aarch64-unknown-linux-musl` PID 1 binary (~343 KiB) that loads 20 boot modules (including `virtio-rng` and `binfmt_misc`), mounts the persistent ext4 block disk, calls `switch_root`, mounts VirtioFS shares (`MS_NOATIME | MS_NODIRATIME`) and optional Rosetta `binfmt_misc`, brings up VirtioNet, supervises `containerd` + `runc` + `dockerd`, and multiplexes control RPC (`5000`), Docker Engine streams (`5001`), `SIGWINCH`-aware PTY shells (`5002`), and TCP port forwarding (`5003`) over `AF_VSOCK` on `std.sys.Poll`.
- **`app/daemon`**: Host Unix-socket daemon (`~/.bloodcrate/run/docker.sock`) supervising `app/vmm` with automatic crash recovery and adaptive memory ballooning (`DISPATCH_SOURCE_TYPE_MEMORYPRESSURE` + guest `/proc/meminfo`), serving Docker Engine HTTP/1.1 routes (`BoundServer.bind_unix`), canonicalized VirtioFS bind-mount translation, off-loop `Outcome.Pipe` / `Outcome.Upgrade` (`101 Switching Protocols` -> `DetachedConn`) handshakes, zero-config + Docker `-p` localhost TCP port forwarding, and an isolated `*.bloodcrate.local` UDP DNS responder on `std.sys.Poll`.
- **`app/cli`**: `bcrate` (and `bcr` alias) built with `@derive(cli.Command)` supporting `start`, `stop`, `status`, `ps`, `images`, `shell`, `dns`, `doctor`, and `version`, localized in `en` and `es` via `blood-i18n`.
- **`pkg/wire`, `pkg/core`, `pkg/l10n`**: Pure Blood logic packages (`caps: []`, zero FFI).
- **`pkg/vz_mac`, `pkg/sys_darwin`, `pkg/sys_linux`**: Quarantined leaf FFI packages wrapping Objective-C ARC `Virtualization.framework`, macOS `SCM_RIGHTS`/TTY/`posix_spawn`/`libproc`, and Linux PID 1 syscalls.

See [docs/architecture.md](docs/architecture.md) for process boundaries, vsock fd ownership, and memory ballooning details.

## Quick Start (Apple Silicon macOS)

```sh
git config core.hooksPath .githooks
./scripts/gate.sh
./scripts/vm/build-rootfs.sh
./dist/bcrate start
export DOCKER_HOST="unix://$HOME/.bloodcrate/run/docker.sock"
docker run --rm alpine echo hello
./dist/bcrate stop
```

To run the full end-to-end verification suites:

```sh
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
```

## License

Dual-licensed under either of:

- MIT License ([LICENSE-MIT](LICENSE-MIT))
- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE))

at your option.
