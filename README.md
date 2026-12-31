<p align="center">
  <img src="docs/screenshots/icon-192.png" alt="Blood Crate Liquid Glass obsidian and ruby hexagon cube emblem" width="112" height="112">
</p>

<h1 align="center">Blood Crate</h1>

<p align="center">
  <b>Fast, Quiet Docker-Compatible Container Engine &amp; Instant Linux VM Runtime for Apple Silicon macOS</b><br>
  <i>Built in Blood 0.0.28 · Apple <code>Virtualization.framework</code> · VirtioFS · Rosetta x86 · APFS zero-copy clones · Adaptive memory balloon · Native Metal UI &amp; CLI</i>
</p>

<p align="center">
  <a href="https://bloodcrate.com/"><img src="https://img.shields.io/badge/website-bloodcrate.com-D9384E?style=flat" alt="Website: bloodcrate.com"></a>
  <a href="https://github.com/FernandoX7/blood-crate/releases/tag/v0.1.0"><img src="https://img.shields.io/badge/release-v0.1.0-059669?style=flat" alt="Release: v0.1.0"></a>
  <a href="#license"><img src="https://img.shields.io/badge/license-MIT%20OR%20Apache--2.0-475569?style=flat" alt="License: MIT OR Apache-2.0"></a>
  <a href="#install"><img src="https://img.shields.io/badge/macOS-Apple%20Silicon%2015%2B%20Sequoia-0F172A?style=flat&logo=apple&logoColor=FFFFFF" alt="macOS Apple Silicon 15+ Sequoia"></a>
  <br>
  <a href="#architecture"><img src="https://img.shields.io/badge/Blood-0.0.28-D9384E?style=flat" alt="Built with Blood 0.0.28"></a>
  <a href="https://github.com/FernandoX7/homebrew-tap"><img src="https://img.shields.io/badge/Homebrew-fernandox7%2Ftap%2Fbloodcrate-FBB040?style=flat&logo=homebrew&logoColor=121418" alt="Homebrew Cask: fernandox7/tap/bloodcrate"></a>
  <a href="https://bloodcrate.com/docs"><img src="https://img.shields.io/badge/docs-bloodcrate.com%2Fdocs-6366F1?style=flat" alt="Documentation: bloodcrate.com/docs"></a>
  <a href="docs/release.md"><img src="https://img.shields.io/badge/macOS%20Signing-Developer%20ID%20%2B%20Notarized-0D9488?style=flat" alt="Developer ID Signed and Apple Notarized"></a>
</p>

<p align="center">
  <a href="https://bloodcrate.com/">Website</a> ·
  <a href="https://bloodcrate.com/docs">Docs</a> ·
  <a href="#install">Install</a> ·
  <a href="#visual-showcase">Showcase</a> ·
  <a href="#why-blood-crate">Why Blood Crate</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#build-and-verify-from-source">Build &amp; QA</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="#license">License</a>
</p>

<p align="center">
  <img src="docs/screenshots/app-containers-dark.png" alt="Blood Crate native Metal macOS desktop app in Dark appearance at 2x Retina showing Containers, live status bar with 4 vCPU and adaptive memory balloon, instant search filter, and native Terminal and Logs actions" width="940">
</p>

<p align="center"><i>Live 2× Retina capture of <code>BloodCrate.app</code> (Dark Obsidian, Apple Silicon macOS): native Metal interface with vibrant <code>Toolbar.Unified</code> sidebar, live container list, fuzzy search, one-click ANSI/TrueColor interactive terminals, and adaptive RAM telemetry.</i></p>

<table width="100%">
  <tr>
    <td align="center" width="25%"><b>Drop-in Docker &amp; Compose</b><br><sub>Standard Unix socket · <code>.bloodcrate.local</code> DNS</sub></td>
    <td align="center" width="25%"><b>Instant Linux Machines</b><br><sub>Alpine · Debian · Ubuntu · Rosetta x86</sub></td>
    <td align="center" width="25%"><b>APFS Clones &amp; Balloon</b><br><sub>Zero-copy snapshots · Dynamic RAM reclaim</sub></td>
    <td align="center" width="25%"><b>Native Metal App &amp; CLI</b><br><sub>Zero Electron · Free <code>MIT OR Apache-2.0</code></sub></td>
  </tr>
</table>

<p align="center"><sub><b>Free &amp; Open Source Forever:</b> Blood Crate is dual-licensed under <b>MIT OR Apache-2.0</b> for personal developers, open-source maintainers, startups, and enterprise teams. Zero accounts, zero telemetry, zero seat fees, and zero kernel extensions.</sub></p>

---

<a id="install"></a>
## Install (`v0.1.0`)

Requires an **Apple Silicon Mac** (`M1`, `M2`, `M3`, `M4`, or newer `arm64`) running **macOS 15 Sequoia or newer**. Intel Macs are not supported.

### Option 1: Homebrew Cask (Recommended)

Installs Developer ID-signed, Apple-notarized `BloodCrate.app` into `/Applications` and links the `bcrate` (and `bcr` shorthand) CLI into your Homebrew prefix:

```sh
brew install --cask fernandox7/tap/bloodcrate
```

Blood Crate declares `auto_updates true` backed by its Ed25519-signed Sparkle feed ([`https://bloodcrate.com/updates/macos/appcast.xml`](https://bloodcrate.com/updates/macos/appcast.xml)). To uninstall cleanly (`--zap` also removes local VM disks, caches, and preferences):

```sh
brew uninstall --cask bloodcrate
# Or remove app + local runtime state:
brew uninstall --cask --zap bloodcrate
```

### Option 2: Direct Apple Silicon `.dmg`

Download the signed, dual-notarized Apple Silicon disk image directly from GitHub Releases:

- **Disk Image:** [`BloodCrate-0.1.0-arm64.dmg`](https://github.com/FernandoX7/blood-crate/releases/download/v0.1.0/BloodCrate-0.1.0-arm64.dmg) (`11.3 MB`)
- **All Release Assets & Checksums:** [GitHub Release `v0.1.0`](https://github.com/FernandoX7/blood-crate/releases/tag/v0.1.0)
- **SHA-256:** `7f5eb9f3793c4f5f209c5331955e9a57f5c3a5b0805871bd30fe4a55873288f5`

Verify the checksum before opening the disk image and dragging `BloodCrate.app` into `/Applications`:

```sh
echo "7f5eb9f3793c4f5f209c5331955e9a57f5c3a5b0805871bd30fe4a55873288f5  BloodCrate-0.1.0-arm64.dmg" | shasum -a 256 -c -
```

---

<a id="visual-showcase"></a>
## Visual Showcase

Every view is rendered natively on Apple Silicon Metal with Blood `pkg/ui`, `pkg/vt` (ANSI 16/256/24-bit TrueColor terminal), and [DESIGN.md](DESIGN.md) single-source-of-truth design tokens across Dark and Light macOS appearances:

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/app-containers-light.png" alt="Blood Crate Containers view in Light Porcelain appearance at 2x Retina showing running containers, search filter, and native actions">
      <br><sub><b>Containers (Light Porcelain):</b> Instant container search, live status, port mappings, streaming logs, and embedded ANSI/TrueColor Metal terminal drawers.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/app-machines-dark.png" alt="Blood Crate Linux Machines view in Dark Obsidian appearance at 2x Retina showing Alpine, Debian, and Ubuntu VMs with APFS snapshots and SSH access">
      <br><sub><b>Linux Machines (Dark Obsidian):</b> One-click Alpine, Debian, and Ubuntu arm64 VMs with <code>.bloodcrate.local</code> DNS, SSH agent forwarding, and APFS clones &amp; snapshots.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/app-machines-light.png" alt="Blood Crate Linux Machines view in Light Porcelain appearance at 2x Retina">
      <br><sub><b>Linux Machines (Light Porcelain):</b> Instant zero-copy APFS cloning and point-in-time snapshot restore directly from the native interface or <code>bcrate machine</code> CLI.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/app-storage-dark.png" alt="Blood Crate Images, Volumes and Unified Storage view in Dark Obsidian appearance at 2x Retina showing sparse APFS disk usage and Compact APFS Storage action">
      <br><sub><b>Unified APFS Storage (Dark &amp; <a href="docs/screenshots/app-storage-light.png">Light</a>):</b> Sparse APFS on-disk vs logical accounting across Docker disks, images, volumes, and Linux VMs with one-click <code>FITRIM</code> + <code>F_PUNCHHOLE</code> compaction.</sub>
    </td>
  </tr>
</table>

---

<a id="why-blood-crate"></a>
## Why Blood Crate?

| Differentiator | Engineering Reality |
|---|---|
| **Process-Isolated Hypervisor** | `app/vmm` is a dedicated minimal binary with `com.apple.security.virtualization` only; it parses zero HTTP, JSON, or DNS traffic, links zero AppKit/Sparkle frameworks, verifies control-socket peers fail-closed (`UID` + `LOCAL_PEERPID`), and transfers `dup()`'d `AF_VSOCK` fds over `SCM_RIGHTS`. |
| **Drop-in Docker &amp; Compose** | Standard user-scoped `0600` Unix socket (`~/.bloodcrate/run/docker.sock`) with zero-wakeup `std.sys.Poll` streaming/hijack reactors (`HTTP 101 Switching Protocols`), ancestor-walking VirtioFS bind-mount translation, localhost TCP port forwarding, and automatic `*.bloodcrate.local` local DNS. |
| **Instant Linux VMs &amp; Rosetta x86** | Full `arm64` Alpine, Debian, and Ubuntu machines on Apple `Virtualization.framework`, optional Apple Silicon Rosetta `binfmt_misc` (`linux/amd64`) translation, and multiplexed `AF_VSOCK:5005` host `$SSH_AUTH_SOCK` + bounded clipboard bridging without writing private keys to guest disks. |
| **APFS Zero-Copy Clones &amp; Adaptive Balloon** | Native `clonefile(2)` machine cloning and snapshots complete in milliseconds, sparse disks compact via guest `FITRIM` + APFS `F_PUNCHHOLE`, and `VZVirtioTraditionalMemoryBalloonDeviceConfiguration` (`init_on_alloc=0`) reclaims idle guest RAM under macOS `DISPATCH_SOURCE_TYPE_MEMORYPRESSURE`. |
| **Native Metal UI &amp; `bcrate` CLI** | Zero Electron, zero Chromium, and zero JVM processes: native Apple Silicon Metal desktop app + `NSStatusItem` menu bar quick switcher + localized `en`/`es` CLI (`bcrate` / `bcr`, `--json`, `bash`/`zsh`/`fish` completions) powered by `blood-i18n v1.3.1`. |
| **License-Clean &amp; Signed Distribution** | 100% `MIT OR Apache-2.0` bundle (zero bundled GPL `.ko`/kernel images; first-run fetches pinned-SHA-256 Alpine kernel artifacts into `~/.cache/bloodcrate/` and packs initramfs locally from our static musl `guest_init`), Developer ID-signed, dual-notarized, with Ed25519-verified Sparkle `2.10.1` updates. |

---

<a id="architecture"></a>
## Architecture

Blood Crate isolates its hypervisor, Linux guest PID 1, host Docker API daemon, CLI, and Metal desktop interface into separate OS processes and strict Blood `0.0.28` package boundaries (zero unaudited Blood TLS/crypto for public internet pulls):

| Component | Path | Responsibilities |
|---|---|---|
| **Hypervisor** | [`app/vmm/`](app/vmm/) | Minimal codesigned process (`com.apple.security.virtualization` only) attaching APFS sparse ext4 block storage, `VZNATNetworkDeviceAttachment`, VirtioFS shares, optional `VZLinuxRosettaDirectoryShare`, and memory ballooning; passes `dup()`'d `AF_VSOCK` fds via `SCM_RIGHTS` after fail-closed `std.sys.Unix.peer` verification. |
| **Linux PID 1** | [`app/guest_init/`](app/guest_init/) | Static `aarch64-unknown-linux-musl` ELF (~342 KiB with `--opt z --lto full`) loading 21 boot modules (`virtio-rng`, `af_packet`, `binfmt_misc`), mounting ext4 + VirtioFS (`MS_NOATIME \| MS_NODIRATIME`) + optional Rosetta `binfmt_misc`, running RFC 2131 DHCPv4 fallback, supervising `containerd` + `runc` + `dockerd` (or `sshd`), and multiplexing vsock ports `5000`-`5005` on `std.sys.Poll`. |
| **Host Daemon** | [`app/daemon/`](app/daemon/) | Supervises `app/vmm` for Docker + named Linux machines with crash recovery, adaptive memory ballooning, APFS `clonefile(2)` cloning/snapshots, sparse `BCMA1` backup export/import, unified `df` + `compact`, Unix-socket Docker HTTP/1.1 (`BoundServer.bind_unix` `0600`) with RFC 9110 hop-by-hop stripping, zero-wakeup `Outcome.Pipe` (`images/create`, `images/{name}/get`, `containers/{id}/stats`, `build`, `logs`, `events`) + `Outcome.Upgrade` (`DetachedConn`) reactors, host VM/machine activity snapshots (`/_bloodcrate/activity`), BuildKit build history & sanitized logs (`/_bloodcrate/builds`), async `BEX1` volume clone & `.tar.gz` export, TCP port forwarding, SSH/clipboard bridge, and `*.bloodcrate.local` UDP DNS. |
| **CLI (`bcrate` / `bcr`)** | [`app/cli/`](app/cli/) | Built with `@derive(cli.Command)` (`cli.run_as` + `cli.complete` for `bash`/`zsh`/`fish`), supporting `start`, `stop`, `status`, `ps`, `images`, `shell`, `machine` (`create`, `list`, `start`, `stop`, `clone`, `snapshot`, `delete`, `shell`, `run`, `export`, `import`), `run`, `ssh`, `df`, `compact`, `dns`, `doctor`, `version`, and `completions`, with UTF-8 width tables, `--json`, and `blood-i18n` `en`/`es` catalogs. |
| **Desktop App** | [`app/gui/`](app/gui/) | Native Metal macOS desktop app (`BloodCrate.app`) and `NSStatusItem` menu bar quick switcher built on Blood `pkg/ui` + `pkg/vt` + [DESIGN.md](DESIGN.md) tokens, with draggable resizable vibrant sidebar (`196-320 pt`, double-click reset), active-tab-gated Live Activity Monitor (sortable CPU/Memory/Network/Disk table + native Metal sparkline cards with zero idle overhead when inactive or hidden), Docker Networks (fuzzy search, IPAM/container inspection, protected built-in `bridge`/`host`/`none` deletion guards), BuildKit Builds (status, duration, cache hit ratio, collapsible sanitized step logs), on-demand lazy Container/Image/Volume/Network Resource Inspector (`Cmd+I`, automatic sensitive env masking + Reveal/Hide, Finder Reveal for bind mounts, streaming `.tar`/`.tar.gz` export & volume clone), localized matte-frosted Quick-Reference Commands sheet (`Cmd+?`), System/Light/Dark appearance, Reduce Motion, fuzzy search, `amd64` Rosetta badges, streaming logs, ANSI/TrueColor terminals with per-glyph CJK/emoji grid alignment, live `en`/`es` switching, and Ed25519 Sparkle `2.10.1` auto-updates with graceful daemon/VMM teardown. |
| **Pure Logic (`caps: []`)** | `pkg/wire`, `pkg/core`, `pkg/l10n` | Zero-FFI capability-free wire framing (`@derive(bind.Pack)`, 1 MiB cap), core types/versioning, and precompiled `blood-i18n v1.3.1` `CompiledCatalog` (`en`/`es`). |
| **Quarantined Leaf FFI** | `pkg/vz_mac`, `pkg/sys_darwin`, `pkg/sys_linux` | Strictly quarantined Objective-C ARC (`-std=c23 -fobjc-arc`) `Virtualization.framework` serial-queue bridge, macOS POSIX/APFS/Sparkle `libobjc` wrappers, and Linux PID 1 syscalls. |

Deep dive: [docs/architecture.md](docs/architecture.md) · Online documentation: [bloodcrate.com/docs](https://bloodcrate.com/docs)

---

<a id="quick-start"></a>
## Quick Start

After installing via Homebrew Cask or `.dmg`, start the runtime and run containers or Linux machines immediately:

```sh
# Start the Blood Crate daemon and Docker VM (fetches pinned Alpine kernel on first run)
bcrate start

# Point standard Docker CLI at Blood Crate (or use `docker context`)
export DOCKER_HOST="unix://$HOME/.bloodcrate/run/docker.sock"
docker run --rm alpine echo "hello from Blood Crate"

# Spin up an instant Alpine Linux VM with automatic SSH agent forwarding & APFS clones
bcrate machine create dev --distro alpine
bcrate ssh dev -- uname -srm
bcrate machine snapshot create dev clean-base
bcrate machine clone dev dev-sandbox

# Inspect unified APFS storage, compact freed blocks, or run health diagnostics
bcrate df
bcrate compact
bcrate doctor

# Gracefully stop the runtime
bcrate stop
```

---

<a id="build-and-verify-from-source"></a>
## Build & Verify from Source (Apple Silicon macOS)

Requires **Blood `0.0.28`** (matching [workspace.blood](workspace.blood)) and macOS 15 Sequoia or newer:

```sh
git config core.hooksPath .githooks

# Full local verification gate (harness, toolchain parity, check, lint --dead, test, --release --guard, macOS + musl)
./scripts/gate.sh

# Build Docker VM rootfs and test locally
./scripts/vm/build-rootfs.sh
./dist/bcrate start
export DOCKER_HOST="unix://$HOME/.bloodcrate/run/docker.sock"
docker run --rm alpine echo hello
./dist/bcrate stop

# Full hardware virtualization proofs, E2E suites, profiling & macOS .app/.dmg packaging
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
./scripts/profile-perf.sh
./scripts/package-macos.sh
```

See [docs/release.md](docs/release.md) for Developer ID signing, dual Apple notarization, Sparkle Ed25519 appcast publishing, and Homebrew Cask release steps.

---

<a id="contributing-and-security"></a>
## Contributing &amp; Security

- **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) for prerequisites (Apple Silicon macOS 15+, Blood `0.0.28`, `ld.lld`, `.githooks`), architectural isolation rules, and local `./scripts/gate.sh` verification.
- **Bugs &amp; Feature Requests:** Open a structured [Bug Report](https://github.com/FernandoX7/blood-crate/issues/new?template=bug_report.yml) or [Feature Request](https://github.com/FernandoX7/blood-crate/issues/new?template=feature_request.yml).
- **Security Vulnerabilities:** Do not open public issues for security bugs. Follow [SECURITY.md](SECURITY.md) and report privately via [GitHub Security Advisories](https://github.com/FernandoX7/blood-crate/security/advisories/new).

---

<a id="license"></a>
## License

Dual-licensed under either of:

- **MIT License** ([LICENSE-MIT](LICENSE-MIT))
- **Apache License, Version 2.0** ([LICENSE-APACHE](LICENSE-APACHE))

at your option.
