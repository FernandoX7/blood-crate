# BloodCrate

Lightweight, ultra-fast Linux VM runtime and Docker-compatible container engine for Apple Silicon macOS, built in **Blood 0.0.25** and Apple's `Virtualization.framework`.

## Architecture Overview

BloodCrate isolates its hypervisor, Linux guest PID 1, and host HTTP/Unix-socket daemon into separate OS processes and strictly separated Blood packages:

- **`app/vmm`**: Minimal hypervisor process (`com.apple.security.virtualization`), parsing zero untrusted HTTP or DNS traffic.
- **`app/guest_init`**: Static `aarch64-unknown-linux-musl` PID 1 binary (~311 KiB) booting Linux 6.12 LTS in < 200 ms, mounting `/proc`, `/sys`, and VirtioFS, and serving `AF_VSOCK` RPC over `std.sys.Poll`.
- **`app/daemon`**: Host Unix-socket daemon using `pkg/http` `BoundServer.bind_unix` and `Outcome.Upgrade` (`101 Switching Protocols` -> `DetachedConn`) with a non-blocking `std.sys.Poll` bidirectional relay.
- **`pkg/wire`, `pkg/core`, `pkg/l10n`**: Pure Blood logic packages (`caps: []`, zero FFI).
- **`pkg/vz_mac`, `pkg/sys_darwin`, `pkg/sys_linux`**: Quarantined leaf FFI packages wrapping Objective-C ARC `Virtualization.framework`, macOS `libproc`/non-blocking I/O, and Linux PID 1 syscalls.

See [docs/architecture.md](docs/architecture.md) for process boundaries, vsock fd ownership, and memory ballooning details.

## Quick Start (Apple Silicon macOS)

```sh
git config core.hooksPath .githooks
./scripts/gate.sh
./scripts/run-spike-proofs.sh
```

## License

Dual-licensed under either of:

- MIT License ([LICENSE-MIT](LICENSE-MIT))
- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE))

at your option.
