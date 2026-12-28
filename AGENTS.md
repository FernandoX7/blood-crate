# BloodCrate: Agent Guide (`AGENTS.md`)

Lightweight, ultra-fast Linux VM runtime and Docker-compatible container engine for Apple Silicon macOS built in **Blood `0.0.25`** (`workspace.blood`), dual-licensed `MIT OR Apache-2.0`. Universal instruction entry point for all coding agents.

## Mandatory First Step (Blood Ground Truth)

LLMs are not pretrained on Blood `0.0.25`. **Never guess Blood syntax, stdlib APIs, package names, or flags.** Before writing Blood code, load [.agents/skills/blood-ground-truth/SKILL.md](.agents/skills/blood-ground-truth/SKILL.md) and query the live toolchain: `blood --version`, `blood guide overview`, `blood guide ffi`, `blood guide packages`, `blood guide concurrency`, `blood guide traps`, `blood map --sig '<mod>.*'`, and `blood show <sym>`.

## Commands

```sh
# Enable repo hooks once per clone
git config core.hooksPath .githooks

# Fast inner loop
blood check
blood test

# Authoritative local quality gate (harness, check, lint --dead, test, guard, macOS VMM build+sign, musl cross-build)
./scripts/gate.sh

# Full end-to-end VM boot + vsock + VirtioFS + HTTP 101 hijack + memory balloon proof
./scripts/run-spike-proofs.sh
```

## Boundary Matrix

| Area | Always | Ask First | Never |
|---|---|---|---|
| **Blood & Isolation** | Keep `app/vmm` free of HTTP/DNS parsing; keep native C/ObjC strictly in `pkg/vz_mac`, `pkg/sys_darwin`, `pkg/sys_linux`; keep `pkg/wire`, `pkg/core`, `pkg/l10n` at `caps: []` with zero FFI. | Bump `workspace.blood` toolchain, add capabilities, or modify `package.lock`. | Guess Blood APIs; use unaudited Blood `pkg/tls` or `std.crypto` for public registry pulls; block `PoolTasks` on raw C/vsock calls. |
| **Virtualization & Guest** | Dispatch all `VZVirtualMachine` calls onto the VM serial `dispatch_queue_t`; `dup()` `VZVirtioSocketConnection.fileDescriptor` before ARC release; pass `init_on_alloc=0` to Linux 6.12 guests; ad-hoc codesign `app/vmm`. | Change pinned kernel/musl SHA-256 versions or VM memory safety ceilings. | Commit binary kernels, initramfs, rootfs images, or musl sysroots into Git; invoke `VZVirtualMachine` off-queue. |
| **CI, Hygiene & Copy** | Keep `.github/workflows/ci.yml` on `workflow_dispatch` ONLY while private; dual-license `MIT OR Apache-2.0` with SPDX headers; keep files `<= 500` soft / `<= 650` hard lines. | Enable `push` or `pull_request` CI triggers (only after repo becomes public). | Emit em dashes (`U+2014`), local home paths, private keys, vendor agent files, or `--no-verify` commits. |
| **Harness & Verification** | Run `./scripts/gate.sh` before finishing; keep root `AGENTS.md <= 100` lines / `<= 5,500` bytes and nested `AGENTS.md <= 80` lines; maintain 100% zero-overlap role ownership. | Add new roles or alter role ownership boundaries. | Create vendor agent files (`.claude`, `.cursorrules`, `CLAUDE.md`, `GEMINI.md`); weaken or skip tests; fabricate metrics. |

## Subtree Context (`AGENTS.md`)

Load nested `AGENTS.md` only when working in that subtree:

| Scope | Guide | Notes |
|---|---|---|
| Apple `Virtualization.framework` ObjC ARC bridge | [pkg/vz_mac/AGENTS.md](pkg/vz_mac/AGENTS.md) | Serial `dispatch_queue_t` affinity, `dup()` vsock fd, memory balloon |
| Linux guest syscalls leaf FFI | [pkg/sys_linux/AGENTS.md](pkg/sys_linux/AGENTS.md) | `mount`, `finit_module`, `AF_VSOCK`, `mmap`/`madvise`, macOS stub |
| Pure wire framing & core invariants | [pkg/wire/AGENTS.md](pkg/wire/AGENTS.md) | `caps: []`, `@derive(bind.Pack)`, 1 MiB frame cap |
| Dedicated minimal hypervisor binary | [app/vmm/AGENTS.md](app/vmm/AGENTS.md) | Zero HTTP/DNS, codesigned with virtualization entitlement |
| Static musl ARM64 Linux PID 1 | [app/guest_init/AGENTS.md](app/guest_init/AGENTS.md) | Cross-compiled via `BLOOD_MUSL_SYSROOT`, `/init` in initramfs |
| Host Unix-socket daemon & HTTP 101 hijack | [app/daemon/AGENTS.md](app/daemon/AGENTS.md) | `BoundServer.bind_unix`, `Outcome.Upgrade`, `DetachedConn` + `Poll` |
| Localized user CLI (`bcrate` / `bcr`) | [app/cli/AGENTS.md](app/cli/AGENTS.md) | `@derive(cli.Command)`, `blood-i18n` `en`/`es`, zero hardcoded strings |
| Native Metal GUI & menu bar app | [app/gui/AGENTS.md](app/gui/AGENTS.md) | `DESIGN.md` tokens, `pkg/ui` + `pkg/vt`, async daemon client |
| Private CI quota guard | [.github/AGENTS.md](.github/AGENTS.md) | Manual `workflow_dispatch` only while private |
| Swarm roles & progressive skills index | [.agents/AGENTS.md](.agents/AGENTS.md) | 5 zero-overlap roles and 7 on-demand AAIF skills |

## Progressive Skills (`.agents/skills/`)

Load `SKILL.md` bodies only when their trigger domain applies:
[blood-ground-truth](.agents/skills/blood-ground-truth/SKILL.md) | [vz-macos-bridge](.agents/skills/vz-macos-bridge/SKILL.md) | [linux-musl-guest](.agents/skills/linux-musl-guest/SKILL.md) | [docker-vsock-net](.agents/skills/docker-vsock-net/SKILL.md) | [design-metal-ui](.agents/skills/design-metal-ui/SKILL.md) | [i18n-cldr-catalog](.agents/skills/i18n-cldr-catalog/SKILL.md) | [verify-fuzz-gates](.agents/skills/verify-fuzz-gates/SKILL.md).

Architecture deep dive: [docs/architecture.md](docs/architecture.md).
