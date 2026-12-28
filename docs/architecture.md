# BloodCrate Architecture

## Process & Safety Isolation

Blood runtime traps exit the process immediately (`exit 101`, skipping `defer`). BloodCrate enforces strict process and capability boundaries:

1. **`app/vmm` (Minimal Hypervisor Process):**
   - Links only `pkg/core`, `pkg/wire`, `pkg/vz_mac`, and `pkg/sys_darwin`.
   - Parses zero untrusted HTTP, JSON, or DNS input.
   - Attaches APFS sparse raw ext4 block storage (`VZVirtioBlockDeviceConfiguration`), outbound VirtioNet (`VZNATNetworkDeviceAttachment`), VirtioFS host shares (`hosthome`, `hosttmp`, `hosttmpdir`), and traditional memory ballooning.
   - Continuously drains guest serial `console_fd` on a non-blocking `std.sys.Poll` reactor and passes live `dup()`'d `AF_VSOCK` descriptors directly to `app/daemon` over a Unix control socket (`SCM_RIGHTS`).
   - Ad-hoc signed via `scripts/codesign-vmm.sh` with `entitlements/vmm.entitlements` (`com.apple.security.virtualization`).
2. **`app/daemon` (Host API, VMM Supervision & Unix-Socket Hijack Process):**
   - Supervises `app/vmm` (`start`, `stop`, `restart`, `status`, PID tracking, automatic crash recovery without dropping daemon state).
   - Serves Docker-compatible Unix-domain HTTP/1.1 routes on `~/.bloodcrate/run/docker.sock` via `http.BoundServer.bind_unix` and translates macOS host bind mounts into VirtioFS guest mountpoints.
   - Streams image pulls, builds, and container logs via `http.Outcome.Pull` woken by a dedicated non-blocking `std.sys.Poll` waiter.
   - Handles `101 Switching Protocols` upgrades (`/containers/{id}/attach`, `/exec/{id}/start`, `/session`, `/grpc`, `/_bloodcrate/shell`) via `http.Outcome.Upgrade` + `Exchange.on_upgrade` (`DetachedConn.into_fd`), handing off each detached descriptor to a multiplexed non-blocking `std.sys.Poll` relay without blocking `PoolTasks`.
3. **`app/guest_init` (Static Musl ARM64 Linux PID 1):**
   - Cross-compiled on macOS via `BLOOD_MUSL_SYSROOT` (`scripts/vm/setup-musl-sysroot.sh`, pinned Alpine v3.22 SHA-256) with `--target aarch64-unknown-linux-musl`.
   - Mounts `/proc`, `/sys`, `/dev`, `/tmp`, loads virtio/ext4/net/overlay/vsock/fuse/balloon kernel modules, mounts `/dev/vda` (`ext4`, `MS_NOATIME`), calls `switch_root`, configures VirtioNet, and supervises `containerd` + `runc` + `dockerd` (executing public registry HTTPS pulls inside the guest with audited Go TLS).
   - Serves multi-client `AF_VSOCK` listeners on `std.sys.Poll` for control RPC (`5000`, `pkg/wire` + `FITRIM`), Docker Engine stream forwarding (`5001`), and interactive PTY shell sessions (`5002`).
4. **`app/cli` (`bcrate` / `bcr` Localized CLI):**
   - Built with `@derive(cli.Command)` (`start`, `stop`, `status`, `ps`, `images`, `shell`, `doctor`, `version`).
   - All user-facing output routes through `pkg/l10n` (`blood-i18n` CLDR `en`/`es` catalogs with MessageFormat 2.0 plural rules), audited by `scripts/audit-l10n.py --check`.

## Leaf FFI Quarantine

- **Pure crates (`caps: []`, zero FFI):** `pkg/wire`, `pkg/core`, `pkg/l10n`.
- **Leaf FFI crates:** `pkg/vz_mac` (ARC Objective-C `-std=c23 -fobjc-arc`), `pkg/sys_darwin` (`proc_pid_rusage`, `SCM_RIGHTS`, `posix_spawn`, TTY raw mode, non-blocking POSIX I/O), `pkg/sys_linux` (`mount`, `switch_root`, `finit_module`, `AF_VSOCK`, `FITRIM`, `/dev/ptmx` PTY, per-client `AllocSlot` `mmap`/`madvise`, `reboot`).
- **Serial Queue Affinity:** All `VZVirtualMachine` interactions dispatch onto a dedicated serial `dispatch_queue_t`, with semaphore waits strictly outside `dispatch_async` blocks so completion handlers running on the same serial queue never deadlock.
- **`vsock` FD Ownership:** `bc_vz_vm_connect_vsock` calls `dup(conn.fileDescriptor)` inside the completion handler before ARC releases `VZVirtioSocketConnection`, sets `O_NONBLOCK`, `FD_CLOEXEC`, and `SO_NOSIGPIPE`, and transfers ownership into a linear Blood `std.os.Fd`.

## Memory Ballooning on Apple Silicon macOS

- Attach `VZVirtioTraditionalMemoryBalloonDeviceConfiguration` and pass `init_on_alloc=0` on the Linux 6.12 kernel command line. Alpine and Debian 6.12 kernels default to `CONFIG_INIT_ON_ALLOC_DEFAULT_ON=y`, which causes `virtio_balloon` page allocation to zero untouched pages and fault in extra host RAM unless disabled.
- Calling `setTargetVirtualMachineMemorySize:` instructs Linux `virtio_balloon` to inflate and hand freed pages back to `com.apple.Virtualization.VirtualMachine`. On Apple Silicon macOS, `vmmap` confirms `App-Specific Tag 1` dirty guest RAM drops sharply (with reclaimed 128 MB segments reaching `0K` dirty). Note that macOS `footprint` (`phys_footprint`) on `SM=SHM` regions can remain sticky until XNU reclaims those clean `MADV_FREE` pages under host memory pressure (Apple Feedback `FB22614752`).
- Never use unaudited Blood `pkg/tls` or `std.crypto` for public internet registry pulls.
