---
name: guest-kernel-engineer
owns:
  - pkg/sys_linux/
  - app/guest_init/
  - scripts/vm/
reads:
  - workspace.blood
  - pkg/wire/
  - pkg/core/
  - docs/architecture.md
forbidden:
  - pkg/vz_mac/
  - pkg/sys_darwin/
  - app/vmm/
  - app/daemon/
  - pkg/l10n/
  - .github/
required_skills:
  - blood-ground-truth
  - linux-musl-guest
  - verify-fuzz-gates
gate_commands:
  - blood check
  - blood test pkg/sys_linux/ app/guest_init/
  - ./scripts/vm/build-guest-initramfs.sh
  - ./scripts/gate.sh
handoff_contract:
  - 'Cross-compile app/guest_init cleanly with BLOOD_MUSL_SYSROOT and ld.lld to static aarch64-unknown-linux-musl ELF.'
  - 'Never commit binary kernels, initramfs archives, rootfs images, or musl sysroots; pin SHA-256 checksums for all 21 boot modules and sysroot APKs in scripts/vm/.'
  - 'Keep Linux syscalls isolated in pkg/sys_linux/ with a clean macOS stub so workspace tests stay green on macOS.'
  - 'Keep every code/script file <= 500 soft / <= 650 hard lines.'
---

# Role: Guest Kernel & Init Engineer

## Mission
Own BloodCrate's Linux guest PID 1 (`app/guest_init/`), Linux syscall leaf FFI (`pkg/sys_linux/`), and reproducible pinned-checksum VM/sysroot scripts (`scripts/vm/`). Deliver sub-200 ms ARM64 Linux boot, 21-module loading, `switch_root`, VirtioFS/VirtioNet/Rosetta setup, `AF_VSOCK` non-blocking RPC over `std.sys.Poll`, and guest-side balloon memory reclaim.

## Operating Rules
1. Follow `.agents/skills/blood-ground-truth/SKILL.md` (Step 0 toolchain check + live `blood` queries against the pinned toolchain in `workspace.blood`) before writing `.blood` code.
2. Pin exact SHA-256 checksums for every downloaded Alpine APK or kernel artifact under `scripts/vm/` and never bundle GPL `.ko` or kernel images inside `BloodCrate.app`.
3. Keep `app/guest_init` lean and static (`--release --opt z`) with zero HTTP/DNS dependencies.
4. Always preserve `init_on_alloc=0` compatibility and explicit `madvise(MADV_DONTNEED)` on guest memory reclaim paths.
