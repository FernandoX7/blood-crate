# BloodCrate Architecture

## Process & Safety Isolation

Blood runtime traps exit the process immediately (`exit 101`, skipping `defer`). BloodCrate enforces strict process and capability boundaries:

1. **`app/vmm` (Minimal Hypervisor Process):**
   - Links only `pkg/core`, `pkg/wire`, `pkg/vz_mac`, and `pkg/sys_darwin`.
   - Parses zero untrusted HTTP, JSON, or DNS input.
   - Attaches APFS sparse raw ext4 block storage (`VZVirtioBlockDeviceConfiguration`), outbound VirtioNet (`VZNATNetworkDeviceAttachment`), VirtioFS host shares (`hosthome`, `hosttmp`, `hosttmpdir`), optional Apple Silicon `VZLinuxRosettaDirectoryShare` (`rosetta`), and traditional memory ballooning.
   - Continuously drains guest serial `console_fd` on a non-blocking `std.sys.Poll` reactor and passes live `dup()`'d `AF_VSOCK` descriptors directly to `app/daemon` over a Unix control socket (`SCM_RIGHTS`).
   - Ad-hoc signed via `scripts/codesign-vmm.sh` with `entitlements/vmm.entitlements` (`com.apple.security.virtualization`).
2. **`app/daemon` (Host API, Multi-VM Supervision & Unix-Socket Hijack Process):**
   - Supervises `app/vmm` for the container VM and named Linux distro machines (`alpine`, `debian`, `ubuntu`), with PID tracking, automatic crash recovery, APFS `clonefile(2)` zero-copy provisioning/cloning/snapshots, sparse `BCMA1` backup export/import, and unified `df` / `compact` (`FITRIM` + APFS `F_PUNCHHOLE`).
   - Serves Docker-compatible Unix-domain HTTP/1.1 routes on `~/.bloodcrate/run/docker.sock` via `http.BoundServer.bind_unix`, canonicalizing macOS symlinks (including ancestor-walk for non-existent bind mount leaves) and translating `/run/host-services/ssh-auth.sock` / `$SSH_AUTH_SOCK` into VirtioFS / guest paths.
   - Streams image pulls, builds, and container logs via `http.Outcome.Pull` woken by a dedicated non-blocking `std.sys.Poll` waiter, offloads non-upgrade `POST /exec/{id}/start` (`Detach: true`) onto a single non-blocking `std.sys.Poll` pipe reactor (`DockerPipeLane`), and moves upstream `101 Switching Protocols` handshakes off the Exchange loop onto a non-blocking `Poll` handshaker handing `DetachedConn.into_fd` into a multiplexed `std.sys.Poll` relay.
   - Runs zero-config + explicit Docker `-p` localhost TCP port forwarding (`127.0.0.1:<port>` -> `AF_VSOCK:5003`), an isolated `*.bloodcrate.local` UDP DNS responder (`127.0.0.1:10053`) resolving both running containers and Linux machines, an adaptive memory balloon controller driven by guest `/proc/meminfo` and macOS `DISPATCH_SOURCE_TYPE_MEMORYPRESSURE`, guest clock/timezone synchronization, and a multiplexed `AF_VSOCK:5005` host-services bridge forwarding macOS `$SSH_AUTH_SOCK` and bounded clipboard operations without exposing private keys to guest disk.
3. **`app/guest_init` (Static Musl ARM64 Linux PID 1):**
   - Cross-compiled on macOS via `BLOOD_MUSL_SYSROOT` (`scripts/vm/setup-musl-sysroot.sh`, pinned Alpine v3.22 SHA-256) with `--target aarch64-unknown-linux-musl`.
   - Mounts `/proc`, `/sys`, `/dev`, `/tmp`, loads 21 boot kernel modules (including `virtio-rng`, `af_packet`, and `binfmt_misc`), mounts `/dev/vda` (`ext4`, `MS_NOATIME`), calls `switch_root`, mounts VirtioFS shares (`MS_NOATIME | MS_NODIRATIME`) and optional Rosetta `binfmt_misc` (`OCF`), configures VirtioNet (using a self-contained RFC 2131 DHCPv4 client when distro utilities are absent), and supervises `containerd` + `runc` + `dockerd` (executing public registry HTTPS pulls inside the guest with audited Go TLS) or `sshd` in machine mode.
   - Serves multi-client `AF_VSOCK` listeners on `std.sys.Poll` for control RPC + clock sync (`5000`), Docker Engine stream forwarding (`5001`), `SIGWINCH`-aware interactive PTY shells (`5002`, `"BSH1"`), guest TCP forwarding (`5003`, `"BFW1"`), direct exec (`5004`, `"BEX1"` with separate stdout/stderr, PTY `SIGWINCH`, and exact exit codes), and host-services multiplexing (`5005`, bridging `/run/bloodcrate-ssh-agent.sock` and `/run/bloodcrate-clip.sock`).
4. **`app/cli` (`bcrate` / `bcr` Localized CLI):**
   - Built with `@derive(cli.Command)` (`start`, `stop`, `status`, `ps`, `images`, `shell`, `machine`, `run`, `ssh`, `df`, `compact`, `dns`, `doctor`, `version`).
   - All user-facing output routes through `pkg/l10n` (`blood-i18n` CLDR `en`/`es` catalogs with MessageFormat 2.0 plural rules), audited by `scripts/audit-l10n.py --check`.
5. **`app/gui` (`bloodcrate-gui` Native Metal Desktop App & Menu Bar Quick Switcher):**
   - Built with Blood `pkg/ui` (native Apple Silicon Metal renderer), `pkg/ui.app`, `pkg/vt` (VT100 terminal emulation), and `pkg/l10n` (`en`/`es` live switching).
   - Visual tokens (dark/light colors, typography, spacing, radii, borders, elevation, motion) are generated directly from `DESIGN.md` via `scripts/sync-design-tokens.py` (`--write`/`--check`), eliminating hardcoded UI literals.
   - All daemon Unix-socket HTTP/1.1 polling, container log streaming (`follow=1`), and `101 Switching Protocols` interactive terminal sessions run off the Metal render thread on dedicated background actors waking `ui.app.Shell.fd` via a non-blocking wake pipe.
   - Native macOS `NSStatusItem` menu bar quick switcher runs through a quarantined C11/libobjc helper in `pkg/sys_darwin` without linking `AppKit` into `app/vmm`, `app/daemon`, or `app/cli`.

## Leaf FFI Quarantine

- **Pure crates (`caps: []`, zero FFI):** `pkg/wire`, `pkg/core`, `pkg/l10n`.
- **Leaf FFI crates:** `pkg/vz_mac` (ARC Objective-C `-std=c23 -fobjc-arc`), `pkg/sys_darwin` (`proc_pid_rusage`, `SCM_RIGHTS`, `posix_spawn`, TTY raw mode, non-blocking POSIX I/O, APFS `clonefile(2)`, `stat.st_blocks`, `F_PUNCHHOLE`, sparse `BCMA1` archive I/O), `pkg/sys_linux` (`mount`, `switch_root`, `finit_module`, `AF_VSOCK`, `AF_PACKET` DHCPv4, `FITRIM`, `/dev/ptmx` PTY, `clock_settime`, per-client `AllocSlot` `mmap`/`madvise`, `reboot`).
- **Serial Queue Affinity:** All `VZVirtualMachine` interactions dispatch onto a dedicated serial `dispatch_queue_t`, with semaphore waits strictly outside `dispatch_async` blocks so completion handlers running on the same serial queue never deadlock.
- **`vsock` FD Ownership:** `bc_vz_vm_connect_vsock` calls `dup(conn.fileDescriptor)` inside the completion handler before ARC releases `VZVirtioSocketConnection`, sets `O_NONBLOCK`, `FD_CLOEXEC`, and `SO_NOSIGPIPE`, and transfers ownership into a linear Blood `std.os.Fd`.

## Memory Ballooning on Apple Silicon macOS

- Attach `VZVirtioTraditionalMemoryBalloonDeviceConfiguration` and pass `init_on_alloc=0` on the Linux 6.12 kernel command line. Alpine and Debian 6.12 kernels default to `CONFIG_INIT_ON_ALLOC_DEFAULT_ON=y`, which causes `virtio_balloon` page allocation to zero untouched pages and fault in extra host RAM unless disabled.
- Calling `setTargetVirtualMachineMemorySize:` instructs Linux `virtio_balloon` to inflate and hand freed pages back to `com.apple.Virtualization.VirtualMachine`. On Apple Silicon macOS, `vmmap` confirms `App-Specific Tag 1` dirty guest RAM drops sharply (with reclaimed 128 MB segments reaching `0K` dirty). Note that macOS `footprint` (`phys_footprint`) on `SM=SHM` regions can remain sticky until XNU reclaims those clean `MADV_FREE` pages under host memory pressure (Apple Feedback `FB22614752`).
- Never use unaudited Blood `pkg/tls` or `std.crypto` for public internet registry pulls.
