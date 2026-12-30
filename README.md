# BloodCrate

Lightweight, ultra-fast Linux VM runtime and Docker-compatible container engine for Apple Silicon macOS (macOS 15 Sequoia or newer), built in **Blood 0.0.28** and Apple's `Virtualization.framework`.

## Architecture Overview

BloodCrate isolates its hypervisor, Linux guest PID 1, host Docker API daemon, and user CLI into separate OS processes and strictly separated Blood packages:

- **`app/vmm`**: Minimal hypervisor process (`com.apple.security.virtualization`), attaching an APFS sparse ext4 rootfs block device, `VZNATNetworkDeviceAttachment`, VirtioFS shares, optional Apple Silicon `VZLinuxRosettaDirectoryShare`, memory ballooning, fail-closed `std.sys.Unix.peer` (`UID` + macOS `LOCAL_PEERPID`) verification on its Unix control socket, and passing live `dup()`'d `AF_VSOCK` descriptors via `SCM_RIGHTS` without parsing HTTP or DNS traffic.
- **`app/guest_init`**: Static `aarch64-unknown-linux-musl` PID 1 binary (~342 KiB with `--opt z --lto full`) that loads 21 boot modules (including `virtio-rng`, `af_packet`, and `binfmt_misc`), mounts the persistent ext4 block disk, calls `switch_root`, mounts VirtioFS shares (`MS_NOATIME | MS_NODIRATIME`) and optional Rosetta `binfmt_misc`, brings up VirtioNet (with a built-in RFC 2131 DHCPv4 fallback for minimal distros), supervises `containerd` + `runc` + `dockerd` (or `sshd` in Linux machine mode), and multiplexes control RPC + clock sync (`5000`), Docker Engine streams (`5001`), `SIGWINCH`-aware PTY shells (`5002`), TCP port forwarding (`5003`), direct command execution (`5004`), and host-service forwarding (`5005`: `SSH_AUTH_SOCK` + bounded clipboard) over `AF_VSOCK` on `std.sys.Poll`.
- **`app/daemon`**: Host Unix-socket daemon (`~/.bloodcrate/run/docker.sock`) supervising `app/vmm` for the Docker VM and named Linux distro machines with automatic crash recovery, adaptive memory ballooning (`DISPATCH_SOURCE_TYPE_MEMORYPRESSURE` + guest `/proc/meminfo`), APFS `clonefile(2)` machine cloning/snapshots, sparse backup export/import, unified storage `df` and `compact`, Docker Engine HTTP/1.1 routes (`BoundServer.bind_unix`) with RFC 9110 Section 7.6.1 header sanitization, ancestor-walking VirtioFS bind-mount translation, zero-wakeup `std.sys.Waker`/`std.sync.WaitFlag` reactors unifying streaming routes on `Outcome.Pipe` and interactive hijacks on `Outcome.Upgrade` (`101 Switching Protocols` -> `DetachedConn`), zero-config + Docker `-p` localhost TCP port forwarding, `SSH_AUTH_SOCK` + clipboard host-service bridging, and an isolated `*.bloodcrate.local` UDP DNS responder on `std.sys.Poll`.
- **`app/cli`**: `bcrate` (and `bcr` alias) built with `@derive(cli.Command)` (`cli.run_as` single-source versioning + `cli.complete` shell completions) supporting `start`, `stop`, `status`, `ps`, `images`, `shell`, `machine` (`create`, `list`, `start`, `stop`, `clone`, `snapshot`, `delete`, `shell`, `run`, `export`, `import`), `run`, `ssh`, `df`, `compact`, `dns`, `doctor`, `version`, and `completions` (`bash`/`zsh`/`fish`), with UTF-8 display-width tables, `--json` automation output, and zero-allocation `en`/`es` localization via `blood-i18n` (`CompiledCatalog`).
- **`app/gui`**: Native Apple Silicon macOS desktop app (`bloodcrate-gui`, titled "Blood Crate") and `NSStatusItem` menu bar quick switcher built on Blood `pkg/ui` (Metal backend with collapsible vibrant `Toolbar.Unified` sidebar, smooth notched mouse-wheel scrolling, matte-frosted floating overlays, right-click context menus, icon-only anchored delayed tooltips, tactile row hover, and mandatory delete confirmation modal sheets), `pkg/vt` (ANSI 16/256/24-bit TrueColor `vt.Snapshot` terminal with resizable/expandable drawers, wheel-mode-aware precise trackpad and discrete notched scrollback, and `Cmd+V` bracketed paste), and [DESIGN.md](DESIGN.md) single-source-of-truth design tokens (`scripts/sync-design-tokens.py`), supporting 3-way System/Light/Dark appearance, Reduce Motion, macOS keyboard shortcuts, container search/filtering, localized creation ages, `amd64` Rosetta image badges, empty-state quick-start copy, live streaming logs, interactive terminals, Linux machines, unified APFS storage, telemetry, and live `en`/`es` switching completely off the render thread.
- **`pkg/wire`, `pkg/core`, `pkg/l10n`**: Pure Blood logic packages (`caps: []`, zero FFI; `pkg/l10n` precompiles `en`/`es` CLDR MessageFormat 2.0 catalogs once via `blood-i18n v1.3.1` `CompiledCatalog` with zero-alloc single-argument formatting).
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

To run the full end-to-end verification, performance profiling, and macOS packaging suites:

```sh
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
./scripts/profile-perf.sh
./scripts/package-macos.sh
```

See [docs/release.md](docs/release.md) for Developer ID signing, Apple notarization, Homebrew Cask publishing, and the public-repository CI checklist.

## License

Dual-licensed under either of:

- MIT License ([LICENSE-MIT](LICENSE-MIT))
- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE))

at your option.
