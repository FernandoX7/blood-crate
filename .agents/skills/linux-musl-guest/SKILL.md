---
name: linux-musl-guest
description: Static aarch64-unknown-linux-musl cross-compilation via BLOOD_MUSL_SYSROOT, pinned Alpine kernel and sysroot scripts, PID 1 initramfs packing, and AF_VSOCK guest runtime.
---

# Static Musl ARM64 Linux Guest

Use this skill when modifying `pkg/sys_linux/`, `app/guest_init/`, or `scripts/vm/`.

## Reproducible Toolchain & Artifacts

- Never commit binary kernels, initramfs archives, rootfs images, or musl sysroots into Git.
- Always pin SHA-256 checksums in `scripts/vm/setup-musl-sysroot.sh` and `scripts/vm/fetch-kernel.sh`, caching outside the workspace under `${BLOODCRATE_CACHE_DIR:-$HOME/.cache/bloodcrate}`.
- Cross-compile with:
  ```sh
  BLOOD_MUSL_SYSROOT="$SYSROOT" blood build --release --opt z \
    bloodcrate_guest_init.main --target aarch64-unknown-linux-musl -o guest_init
  ```
- Verify the output is `ARM aarch64 ... statically linked` via `file`.

## Guest PID 1 Rules

1. **Header Ordering in C (`pkg/sys_linux/csrc/sys_linux.c`):** Include `<sys/socket.h>` before `<linux/vm_sockets.h>`, and include `<linux/reboot.h>` alongside `<sys/reboot.h>` for musl compatibility.
2. **Module Dependency Order:** Load decompressed `.ko` modules via `SYS_finit_module` in order: `vsock.ko`, `vmw_vsock_virtio_transport_common.ko`, `vmw_vsock_virtio_transport.ko`, `fuse.ko`, `virtiofs.ko`, `virtio_balloon.ko`.
3. **Mount & Signal Ready:** Mount `/proc`, `/sys`, `/dev`, `/tmp`, and VirtioFS (`bloodcrate` -> `/mnt/host`), bind `AF_VSOCK` on `VMADDR_CID_ANY` port `5000`, then emit `BLOODCRATE_GUEST_READY` on `hvc0`.
4. **Non-Blocking Loop:** Serve all `AF_VSOCK` connections on `std.sys.Poll` using `pkg/wire` framed messages.
5. **Reclaim Discipline:** Release test memory with `madvise(MADV_DONTNEED)` + `munmap` so Linux immediately returns pages to the buddy allocator for `virtio_balloon`.
