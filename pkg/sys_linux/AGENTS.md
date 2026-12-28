# pkg/sys_linux: Linux Guest Syscall Bridge Guide

Leaf FFI package providing Linux PID 1 syscalls (`csrc/sys_linux.c`) with a macOS stub (`stub/sys_linux_stub.c`).

- Include `<sys/socket.h>` before `<linux/vm_sockets.h>`, and include `<linux/reboot.h>` alongside `<sys/reboot.h>` for musl cross-compilation.
- Expose `mount`, `finit_module`, `AF_VSOCK` listen/accept, non-blocking read/write/close, `mmap`/`madvise(MADV_DONTNEED)`/`munmap`, bounded file reads, console writes, and `reboot(POWER_OFF)`.
- Keep `stub/sys_linux_stub.c` returning `-ENOSYS` so `blood check` and `blood test` succeed on macOS hosts.
- Load [linux-musl-guest](../../.agents/skills/linux-musl-guest/SKILL.md) before editing.
