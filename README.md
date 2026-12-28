# BloodCrate

Lightweight, ultra-fast Linux VM runtime and Docker-compatible container engine for Apple Silicon macOS, built in **Blood 0.0.25** and Apple's `Virtualization.framework`.

## Architecture Overview

BloodCrate isolates its hypervisor, Linux guest PID 1, host Docker API daemon, and user CLI into separate OS processes and strictly separated Blood packages:

- **`app/vmm`**: Minimal hypervisor process (`com.apple.security.virtualization`), attaching an APFS sparse ext4 rootfs block device, `VZNATNetworkDeviceAttachment`, VirtioFS shares, memory ballooning, and passing live `dup()`'d `AF_VSOCK` descriptors via `SCM_RIGHTS` without parsing HTTP or DNS traffic.
- **`app/guest_init`**: Static `aarch64-unknown-linux-musl` PID 1 binary (~333 KiB) that mounts the persistent ext4 block disk, calls `switch_root`, brings up VirtioNet, supervises `containerd` + `runc` + `dockerd`, and multiplexes control RPC (`5000`), Docker Engine streams (`5001`), and PTY shell sessions (`5002`) over `AF_VSOCK` on `std.sys.Poll`.
- **`app/daemon`**: Host Unix-socket daemon (`~/.bloodcrate/run/docker.sock`) supervising `app/vmm` with automatic crash recovery, implementing Docker Engine HTTP/1.1 routes (`BoundServer.bind_unix`), VirtioFS bind-mount path translation, `Outcome.Pull` streaming, and `Outcome.Upgrade` (`101 Switching Protocols` -> `DetachedConn`) multiplexed on `std.sys.Poll`.
- **`app/cli`**: `bcrate` (and `bcr` alias) built with `@derive(cli.Command)` supporting `start`, `stop`, `status`, `ps`, `images`, `shell`, `doctor`, and `version`, localized in `en` and `es` via `blood-i18n`.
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
