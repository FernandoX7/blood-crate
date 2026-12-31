# Blood Crate: Agent Guide (`AGENTS.md`)

Lightweight, ultra-fast Linux VM runtime and Docker-compatible container engine for Apple Silicon macOS (macOS 15+ Sequoia) built in **Blood** (pinned in `workspace.blood`), dual-licensed `MIT OR Apache-2.0`. Universal agent entry point.

## Mandatory First Step (Blood Ground Truth)

LLMs are not pretrained on Blood. **Never guess syntax, stdlib APIs, package names, or flags.** Before writing Blood code, load [.agents/skills/blood-ground-truth/SKILL.md](.agents/skills/blood-ground-truth/SKILL.md): run Step 0 (`python3 scripts/check-toolchain.py --check-upstream` or `--offline`), then query `blood --version`, `blood guide overview|ffi|packages|concurrency|traps|upgrading|testing|ui|perf`, `blood map --sig '<mod>.*'`, `blood show --docs <sym>`, and `~/.blood/toolchains/v<PIN>/share/skill/`.

## Commands

```sh
# Enable repo hooks once per clone
git config core.hooksPath .githooks

# Fast inner loop & toolchain check
python3 scripts/check-toolchain.py --offline && blood check && blood test

# Authoritative local quality gate (harness, toolchain, check, lint --dead, test, full --release --guard, macOS + musl)
./scripts/gate.sh

# Full VM boot + vsock + VirtioFS + HTTP 101 hijack + memory balloon proof
./scripts/run-spike-proofs.sh
```

## Boundary Matrix

| Area | Always | Ask First | Never |
|---|---|---|---|
| **Blood & Isolation** | Keep `app/vmm` free of HTTP/DNS/TLS/GUI/AppKit; keep C/ObjC in `pkg/vz_mac`, `pkg/sys_darwin`, `pkg/sys_linux`; keep `pkg/wire`, `pkg/core`, `pkg/l10n` at `caps: []` with zero FFI. | Bump `workspace.blood` toolchain, add caps, or edit `package.lock`. | Guess Blood APIs; use unaudited Blood crypto/TLS/BLAKE3 (`std.crypto`, `std.hash` BLAKE3, `crypto`, `crypto.awslc`, `tls`, `tls.awslc`, `bls`, `jwt`, `kzg`, `merkle`, `secp256k1`); block `PoolTasks`. |
| **Virtualization & Guest** | Dispatch `VZVirtualMachine` on serial `dispatch_queue_t`; `dup()` vsock fd before ARC release; pass `init_on_alloc=0` to Linux 6.12; codesign `app/vmm`. | Change pinned kernel/musl SHA-256 versions or VM memory limits. | Commit kernels, initramfs, rootfs images, or musl sysroots; bundle GPL `.ko`/kernels in `.app`; call `VZVirtualMachine` off-queue. |
| **CI, Hygiene & Copy** | Run `ci.yml` on `push`/`pull_request` (`main`) + `workflow_dispatch`; keep `release.yml` strictly `workflow_dispatch`-only; dual-license `MIT OR Apache-2.0` + SPDX; files `<= 500` soft / `<= 650` hard lines; version-parametric prompts. | Alter CI runner matrix or signing environment permissions. | Emit em dashes (`U+2014`), local home paths, private keys, vendor agent files, hardcoded `0.0.XX` in prompts, or `--no-verify` commits. |
| **Harness & Verification** | Run `./scripts/gate.sh` before finishing; keep root `AGENTS.md <= 100` lines / `<= 5,500` bytes and nested `<= 80` lines; maintain 100% zero-overlap role ownership. | Add new roles or alter role ownership boundaries. | Create vendor agent files (`.claude`, `.cursorrules`, `CLAUDE.md`, `GEMINI.md`); weaken/skip tests (no `--skip-tag fuzz`); fabricate metrics. |

## Subtree Context (`AGENTS.md`)

Load nested `AGENTS.md` only when working in that subtree:

| Scope | Guide | Notes |
|---|---|---|
| Apple `Virtualization.framework` ObjC ARC bridge | [pkg/vz_mac/AGENTS.md](pkg/vz_mac/AGENTS.md) | Serial `dispatch_queue_t` affinity, `dup()` vsock fd, memory balloon |
| Linux guest syscalls leaf FFI | [pkg/sys_linux/AGENTS.md](pkg/sys_linux/AGENTS.md) | `mount`, `finit_module`, `AF_VSOCK`, `mmap`/`madvise`, macOS stub |
| Pure wire framing & core invariants | [pkg/wire/AGENTS.md](pkg/wire/AGENTS.md) | `caps: []`, `@derive(bind.Pack)`, 1 MiB frame cap |
| Dedicated minimal hypervisor binary | [app/vmm/AGENTS.md](app/vmm/AGENTS.md) | Zero HTTP/DNS/GUI/AppKit, codesigned with virtualization entitlement |
| Static musl ARM64 Linux PID 1 | [app/guest_init/AGENTS.md](app/guest_init/AGENTS.md) | Cross-compiled via `BLOOD_MUSL_SYSROOT` + `ld.lld`, `/init` in initramfs |
| Host Unix-socket daemon & HTTP 101 hijack | [app/daemon/AGENTS.md](app/daemon/AGENTS.md) | `BoundServer.bind_unix`, `Outcome.Upgrade`, `DetachedConn` + `Poll` |
| Localized user CLI (`bcrate` / `bcr`) | [app/cli/AGENTS.md](app/cli/AGENTS.md) | `@derive(cli.Command)`, `blood-i18n` `en`/`es`, zero hardcoded strings |
| Native Metal GUI & menu bar app | [app/gui/AGENTS.md](app/gui/AGENTS.md) | `DESIGN.md` tokens, `pkg/ui` + `pkg/vt`, async daemon client |
| CI, issue/PR templates & release | [.github/AGENTS.md](.github/AGENTS.md) | Public `ci.yml` (`main`), manual-only `release.yml`, SPDX issue forms & PR template |
| Swarm roles & progressive skills index | [.agents/AGENTS.md](.agents/AGENTS.md) | 5 zero-overlap roles and 7 on-demand AAIF skills |

## Progressive Skills (`.agents/skills/`)

Load `SKILL.md` bodies only when their trigger domain applies:
[blood-ground-truth](.agents/skills/blood-ground-truth/SKILL.md) | [vz-macos-bridge](.agents/skills/vz-macos-bridge/SKILL.md) | [linux-musl-guest](.agents/skills/linux-musl-guest/SKILL.md) | [docker-vsock-net](.agents/skills/docker-vsock-net/SKILL.md) | [design-metal-ui](.agents/skills/design-metal-ui/SKILL.md) | [i18n-cldr-catalog](.agents/skills/i18n-cldr-catalog/SKILL.md) | [verify-fuzz-gates](.agents/skills/verify-fuzz-gates/SKILL.md).

Guides: [docs/architecture.md](docs/architecture.md) | [CONTRIBUTING.md](CONTRIBUTING.md) | [SECURITY.md](SECURITY.md).
