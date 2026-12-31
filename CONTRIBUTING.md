# Contributing to Blood Crate

Thank you for your interest in contributing to **Blood Crate** (`bloodcrate.com`), a fast, quiet Docker-compatible container engine and Linux VM runtime for Apple Silicon macOS.

Please read [AGENTS.md](AGENTS.md) and [docs/architecture.md](docs/architecture.md) alongside this guide before opening a pull request.

## Prerequisites

- **Hardware & OS:** Apple Silicon Mac (`arm64`) running **macOS 15 Sequoia or newer** (Intel Macs are not supported).
- **Blood Toolchain (`0.0.28`):** Install the exact Blood toolchain pinned in [workspace.blood](workspace.blood) (`0.0.28`).
  - Never guess Blood syntax, stdlib APIs, package names, or compiler flags. Query the live toolchain directly:
    - `blood --version`
    - `blood guide overview|ffi|packages|concurrency|traps|upgrading|testing|ui|perf`
    - `blood map --sig '<module>.*'`
    - `blood show --docs <symbol>`
- **Cross-Linker (`ld.lld`):** Install LLVM's `lld` (`brew install lld`) and ensure `ld.lld` is on `PATH` to cross-compile the static `aarch64-unknown-linux-musl` Linux guest PID 1 (`app/guest_init`).
- **Git Hooks (Required Once Per Clone):**
  ```sh
  git config core.hooksPath .githooks
  ```

## Development Loop & Quality Gates

Run the fast inner loop while iterating:

```sh
python3 scripts/check-toolchain.py --offline && blood check && blood test
```

Before opening a pull request, run the authoritative local gate (the same gate enforced by public `macos-15` CI):

```sh
BLOOD_JOBS=4 ./scripts/gate.sh
```

`./scripts/gate.sh` verifies:
1. AI harness rules, 100% zero-overlap role ownership, YAML validity, SPDX headers, link integrity, toolchain/minos parity (`scripts/check-harness.py`, `scripts/check-toolchain.py --offline`), shell syntax, `DESIGN.md` token sync, `blood-i18n` `en`/`es` parity, and release Python unit tests.
2. `blood check --all-errors` and `blood lint --dead` (including lexicon checks from `blood-lint.json`).
3. `blood test` (dev), `blood test --release --guard` (all tests including `std.Tape` fuzz targets; never skip `--tag fuzz`), and `blood test --tag fuzz --fuzz 100`.
4. Native macOS `-O3 --lto thin` builds (`bloodcrate-vmm`, `bloodcrate-daemon`, `bcrate`/`bcr`, `bloodcrate-gui`), VMM entitlements codesigning, C stub `-Werror` compilation, and static `aarch64-unknown-linux-musl` `app/guest_init` + initramfs cross-build.

When changing VM, networking, Linux machines, GUI, or packaging internals, also run the relevant deeper checks:

```sh
blood test --asan
blood test --ubsan
blood test --tsan pkg/ app/vmm/ app/guest_init/ app/daemon/ app/cli/
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
./scripts/verify-e2e-gui.sh
```

## Hard Architectural Boundaries

Blood Crate enforces strict process, capability, and dependency boundaries (mechanically verified by [scripts/check-harness.py](scripts/check-harness.py)):

- **`app/vmm` Isolation:** Blood runtime traps exit immediately (`exit 101`, skipping `defer`). `app/vmm` stays a minimal hypervisor process carrying only `com.apple.security.virtualization` with zero HTTP, JSON, DNS, TLS, GUI, or AppKit dependencies. It verifies control-socket peers fail-closed (`UID` + `LOCAL_PEERPID`) and hands `dup()`'d `AF_VSOCK` descriptors to `app/daemon` over `SCM_RIGHTS`.
- **Pure Capability-Free Packages (`caps: []`):** `pkg/wire`, `pkg/core`, and `pkg/l10n` MUST remain strictly `caps: []` with zero FFI.
- **Quarantined Leaf FFI:** Native C and Objective-C ARC (`-std=c23 -fobjc-arc`) code lives strictly in `pkg/vz_mac`, `pkg/sys_darwin`, and `pkg/sys_linux` (with `ui.desktop` restricted to `app/gui`). Never link `AppKit` or `Sparkle` into `app/vmm`, `app/daemon`, or `app/cli`.
- **Zero Unaudited Blood Crypto or TLS:** Never depend on or call unaudited Blood crypto, TLS, or BLAKE3 modules (`std.crypto`, `std.hash` BLAKE3, `crypto`, `crypto.awslc`, `tls`, `tls.awslc`, `http.tls`, `bls`, `jwt`, `kzg`, `merkle`, `secp256k1`). Public HTTPS container registry pulls run inside the Linux guest via audited Go TLS in `dockerd`/`containerd`.
- **Single-Source Design Tokens:** Edit UI colors, spacing, typography, and motion tokens only in [DESIGN.md](DESIGN.md) and regenerate code with `python3 scripts/sync-design-tokens.py --write` (verified by `--check`, zero raw literals).
- **100% Localization Parity (`en`/`es`):** Route all CLI and GUI user-facing copy and accessibility labels through `pkg/l10n` (`blood-i18n` `CompiledCatalog`), verified by `python3 scripts/audit-l10n.py --check`.
- **No Committed VM Binaries or GPL Bundling:** Never commit kernels, initramfs archives, rootfs images, musl sysroots, or `.dmg` files, and never bundle GPL kernels or `.ko` modules inside `BloodCrate.app`.

## Hygiene, Style & Commit Guidelines

- **Product Naming:** Always write **`Blood Crate`** as two words in user-facing prose, UI strings, and documentation (keep exact filenames and identifiers such as `BloodCrate.app`, `bcrate`, and `BloodCrate-0.1.0-arm64.dmg` intact).
- **Clean Text Hygiene:** Emit zero em dashes (`U+2014`), zero local home directory paths, zero competitor trademarks, and zero private keys.
- **File Size Budgets:** Keep source, script, and test files at `<= 500` lines soft / `<= 650` lines hard.
- **AI Harness & Ownership Sync:** Blood Crate follows the open AAIF [AGENTS.md](AGENTS.md) + `.agents/` standard with zero vendor-specific agent files. If you add a new root file, assign it to exactly one role in `.agents/roles/` (for root community/docs/CI files, update [.agents/roles/qa-harness-release-auditor.md](.agents/roles/qa-harness-release-auditor.md) `owns:`) and keep root `AGENTS.md <= 100` lines / `<= 5,500` bytes.
- **Atomic Conventional Commits:** Use focused Conventional Commits (`feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`, `ci(scope): ...`) and never bypass hooks with `--no-verify`.

## Licensing & SPDX Headers

By contributing to Blood Crate, you agree that your contributions are dual-licensed under:

- **MIT License** ([LICENSE-MIT](LICENSE-MIT))
- **Apache License, Version 2.0** ([LICENSE-APACHE](LICENSE-APACHE))

at the user's option. Every source, script, hook, and YAML file (other than `workspace.blood` and `package.blood`) MUST include the SPDX header within its first three lines:

```text
SPDX-License-Identifier: MIT OR Apache-2.0
```

## Reporting Security Issues

Please do not open public issues or pull requests for security vulnerabilities. Follow the private disclosure instructions in [SECURITY.md](SECURITY.md).
