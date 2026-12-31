# Security Policy

## Supported Versions

Security fixes are released for the latest `0.1.x` patch series on Apple Silicon macOS (macOS 15 Sequoia or newer):

| Version | Supported |
|---|---|
| `0.1.x` (latest) | Yes |
| `< 0.1.0` | No |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues, pull requests, or public channels.**

Submit vulnerability reports privately using **GitHub Security Advisories**:

- Private report URL: [https://github.com/FernandoX7/blood-crate/security/advisories/new](https://github.com/FernandoX7/blood-crate/security/advisories/new)

To help us reproduce and resolve the issue quickly, please include:

- Affected **Blood Crate** version (`bcrate version`) and install method (Homebrew Cask, `.dmg`, or source build).
- macOS version and Apple Silicon hardware (`sw_vers && uname -m`).
- Affected component (`app/vmm`, `app/daemon`, `app/guest_init`, `app/gui`, `app/cli`, Sparkle updater, or packaging/release tooling).
- Minimal reproduction steps or proof of concept, plus your assessment of potential impact.

We aim to acknowledge private reports within **72 hours**, coordinate triage and fix validation privately, and publish an advisory once a patched release is available.

## Security Architecture & Privacy Posture

Blood Crate is designed around least-privilege process boundaries, audited system/guest cryptography, verified updates, and zero telemetry:

- **Hardware Virtualization & Minimal VMM Isolation:** Linux containers and machines run inside Apple `Virtualization.framework` virtual machines hosted by `app/vmm`, a dedicated minimal binary holding only `com.apple.security.virtualization`. `app/vmm` parses zero HTTP, JSON, DNS, TLS, or GUI input and never links `AppKit` or `Sparkle`. All other bundled macOS executables (`bloodcrate-gui`, `bloodcrate-daemon`, `bcrate`, and Sparkle helpers) run under Developer ID Hardened Runtime with empty `{}` entitlements.
- **Fail-Closed Local Sockets & Peer Verification:** Host Unix sockets (including `~/.bloodcrate/run/docker.sock` and VMM control sockets) are created atomically with mode `0600` (`listen_with_mode`). Control-socket connections, interactive HTTP `101` upgrades, and SSH-agent forwarding enforce fail-closed peer UID checks (`std.sys.Unix.peer` UID + macOS `LOCAL_PEERPID`). Host SSH private keys stay on macOS and are bridged over `AF_VSOCK:5005` rather than copied into guest disks.
- **Zero Unaudited Blood Crypto or TLS:** Blood Crate prohibits direct use of unaudited Blood crypto, TLS, or BLAKE3 modules (mechanically enforced by [scripts/check-harness.py](scripts/check-harness.py)). Public HTTPS image pulls execute inside the isolated Linux guest using audited Go TLS in `dockerd`/`containerd`, and macOS HTTPS update transport uses Apple platform TLS.
- **Signed, Dual-Notarized Releases & Sparkle Ed25519 Auto-Updates:** Release builds of `BloodCrate.app` and `BloodCrate-<version>-arm64.dmg` are signed inside-out with Developer ID Application + Hardened Runtime, dual-notarized and stapled by Apple (`syspolicy_check distribution` verified), and updated via MIT-licensed Sparkle `2.10.1` pinned by SHA-256 (`SUFeedURL=https://bloodcrate.com/updates/macos/appcast.xml`, Ed25519 signature verification with `SURequireSignedFeed=true`, `SUVerifyUpdateBeforeExtraction=true`, and `SUEnableJavaScript=false`). Before Sparkle replaces the app bundle, Blood Crate gracefully stops `bloodcrate-daemon` and active VMM processes.
- **Checksum-Pinned Runtime Artifacts:** `BloodCrate.app` contains zero bundled GPL kernels or `.ko` modules. First-run kernel, module, and rootfs downloads are verified against pinned SHA-256 checksums.
- **Zero Accounts & Zero Telemetry:** Blood Crate requires no account or license server and collects zero analytics, usage metrics, or crash telemetry. The only outbound network traffic initiated by the app itself consists of user-triggered runtime downloads and Sparkle update-feed checks against `https://bloodcrate.com/updates/macos/appcast.xml`.
