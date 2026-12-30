---
name: linux-musl-guest
description: Static aarch64-unknown-linux-musl cross-compilation via BLOOD_MUSL_SYSROOT and ld.lld, pinned Alpine kernel and 21 boot modules, PID 1 initramfs packing, and AF_VSOCK guest runtime.
---

# Static Musl ARM64 Linux Guest

Use this skill when modifying `pkg/sys_linux/`, `app/guest_init/`, or `scripts/vm/`.

## Reproducible Toolchain & Artifacts

- Never commit binary kernels, initramfs archives, rootfs images, or musl sysroots into Git, and never bundle GPL `.ko` or kernel images inside `BloodCrate.app`.
- Always pin SHA-256 checksums in `scripts/vm/setup-musl-sysroot.sh` and `scripts/vm/fetch-kernel.sh`, caching outside the workspace under `${BLOODCRATE_CACHE_DIR:-$HOME/.cache/bloodcrate}`.
- Static ELF cross-linking on macOS requires `ld.lld` (`brew install lld`) alongside `BLOOD_MUSL_SYSROOT`:
  ```sh
  BLOOD_MUSL_SYSROOT="$SYSROOT" blood build --release --opt z --lto full \
    bloodcrate_guest_init.main --target aarch64-unknown-linux-musl -o guest_init
  ```
- Verify the output is `ARM aarch64 ... statically linked` via `file`.

## Guest PID 1 Rules

1. **Header Ordering in C (`pkg/sys_linux/csrc/sys_linux.c`):** Include `<sys/socket.h>` before `<linux/vm_sockets.h>`, and include `<linux/reboot.h>` alongside `<sys/reboot.h>` for musl compatibility.
2. **21 Pinned Boot Modules (Dependency Order):** Load decompressed `.ko` modules via `SYS_finit_module` matching `scripts/vm/fetch-kernel.sh`: `rng-core.ko`, `virtio-rng.ko`, `vsock.ko`, `vmw_vsock_virtio_transport_common.ko`, `vmw_vsock_virtio_transport.ko`, `fuse.ko`, `virtiofs.ko`, `virtio_balloon.ko`, `virtio_blk.ko`, `crc16.ko`, `crc32c_generic.ko`, `libcrc32c.ko`, `mbcache.ko`, `jbd2.ko`, `ext4.ko`, `failover.ko`, `net_failover.ko`, `virtio_net.ko`, `af_packet.ko`, `overlay.ko`, `binfmt_misc.ko`.
3. **Mount, `switch_root` & Signal Ready:** Mount `/proc`, `/sys`, `/dev`, `/tmp`, mount the persistent ext4 block disk and `switch_root`, mount VirtioFS shares (`MS_NOATIME | MS_NODIRATIME`) and optional Rosetta `binfmt_misc`, bring up VirtioNet, bind `AF_VSOCK` listeners (`5000` control/clock, `5001` Docker, `5002` PTY shell, `5003` TCP forward, `5004` exec, `5005` host services), then emit `BLOODCRATE_GUEST_READY` on `hvc0`.
4. **Non-Blocking Loop:** Serve all `AF_VSOCK` connections on `std.sys.Poll` using `pkg/wire` framed messages.
5. **Reclaim Discipline:** Preserve `init_on_alloc=0` cmdline compatibility and release test memory with `madvise(MADV_DONTNEED)` + `munmap` so Linux returns pages to the buddy allocator for `virtio_balloon`.
