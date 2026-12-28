# app/cli (`bcrate` / `bcr`)

User-facing CLI for BloodCrate (`bcrate`, symlinked as `bcr`), built with Blood `@derive(cli.Command)` and localized in `en`/`es` through `pkg/l10n` (`blood-i18n`).

## Commands

- `start` (`--cpus`, `--memory-mib`, `--symlink-docker-sock`, `--data-dir`): ensures `bloodcrate-daemon` is running and waits until the Linux VM and guest container runtime report ready.
- `stop`: gracefully stops the BloodCrate daemon and Linux VM.
- `status`: displays runtime state, hypervisor PID, resource allocation, uptime, guest IP, container count, and socket/disk paths.
- `ps` (`-a` / `--all`): lists containers from the Docker Engine API.
- `images`: lists container images with locale-formatted byte sizes.
- `shell`: upgrades `POST /_bloodcrate/shell` (`101 Switching Protocols`) to an interactive PTY shell over `AF_VSOCK`.
- `doctor`: validates codesigned `bloodcrate-vmm`, daemon binary, kernel, initramfs, rootfs, daemon health, `docker` CLI, and socket.
- `version`: reports BloodCrate CLI and Docker Engine API versions.

## Hard Rules

1. **Zero Hardcoded User-Facing Strings:** Route all user-facing prose, labels, and errors through `bloodcrate_l10n` (`scripts/audit-l10n.py --check` enforces this).
2. **TTY Hygiene:** Always restore raw terminal state via `defer` when `shell` exits.
3. **No Direct FFI Declarations:** Native Darwin helpers (TTY raw mode, detached spawn, symlink) live strictly in `pkg/sys_darwin`.
4. **File Budgets:** Keep every source file `<= 500` lines soft / `<= 650` lines hard.
