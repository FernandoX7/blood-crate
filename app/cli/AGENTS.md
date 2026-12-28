# app/cli (`bcrate` / `bcr`)

User-facing CLI for BloodCrate (`bcrate`, symlinked as `bcr`), built with Blood `@derive(cli.Command)` and localized in `en`/`es` through `pkg/l10n` (`blood-i18n`).

## Commands

- `start` (`--cpus`, `--memory-mib`, `--no-rosetta`, `--no-clipboard`, `--dns-port`, `--symlink-docker-sock`, `--docker-sock-link`, `--data-dir`): ensures `bloodcrate-daemon` is running and waits until the Linux VM and guest container runtime report ready.
- `stop`: gracefully stops the BloodCrate daemon and Linux VM.
- `status`: displays runtime state, hypervisor PID, resource allocation, live adaptive balloon target, guest memory stats, Rosetta emulation state, local DNS endpoint, forwarded port counts, uptime, guest IP, container count, and socket/disk paths.
- `ps` (`-a` / `--all`): lists containers from the Docker Engine API.
- `images`: lists container images with locale-formatted byte sizes.
- `shell`: upgrades `POST /_bloodcrate/shell` (`101 Switching Protocols`) to an interactive PTY shell over `AF_VSOCK:5002` with `SIGWINCH` resize forwarding.
- `machine` (alias `m`): manages first-class Linux distro machines (`create`, `list`/`ls`, `start`, `stop`, `clone`, `snapshot`, `delete`/`rm`, `shell`, `run`, `export`, `import`, hidden `proxy`).
- `run`: direct non-interactive (separate stdout/stderr) or TTY (`-t`, `SIGWINCH`) command execution inside a Linux machine over `AF_VSOCK:5004` (`BEX1`), preserving exact exit codes and forwarding `$SSH_AUTH_SOCK`.
- `ssh`: zero-config machine SSH access and managed `~/.bloodcrate/ssh/config` integration (`--config`, `--setup-config`, `--ssh-config-path`).
- `df`: unified localized (`en`/`es`) Docker + APFS sparse machine storage usage (logical vs on-disk `st_blocks`).
- `compact`: live guest `FITRIM` and offline APFS `F_PUNCHHOLE` disk compaction with reclaimed byte reporting.
- `dns` (`--setup`, `--resolver-path`): inspects or configures macOS `/etc/resolver/bloodcrate.local` without requiring root for status checks.
- `doctor`: validates codesigned `bloodcrate-vmm`, daemon binary, kernel, initramfs, rootfs, daemon health, `docker` CLI, socket, Rosetta availability, and DNS resolver status.
- `version`: reports BloodCrate CLI and Docker Engine API versions.

## Hard Rules

1. **Zero Hardcoded User-Facing Strings:** Route all user-facing prose, labels, and errors through `bloodcrate_l10n` (`scripts/audit-l10n.py --check` enforces this).
2. **TTY Hygiene:** Always restore raw terminal state via `defer` when `shell` exits.
3. **No Direct FFI Declarations:** Native Darwin helpers (TTY raw mode, detached spawn, symlink) live strictly in `pkg/sys_darwin`.
4. **File Budgets:** Keep every source file `<= 500` lines soft / `<= 650` lines hard.
