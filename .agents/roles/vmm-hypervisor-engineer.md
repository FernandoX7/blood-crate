---
name: vmm-hypervisor-engineer
owns:
  - pkg/vz_mac/
  - pkg/sys_darwin/
  - app/vmm/
  - entitlements/
  - scripts/codesign-vmm.sh
reads:
  - workspace.blood
  - pkg/core/
  - pkg/wire/
  - docs/architecture.md
forbidden:
  - pkg/sys_linux/
  - app/guest_init/
  - app/daemon/
  - pkg/l10n/
  - .github/
  - .githooks/
required_skills:
  - blood-ground-truth
  - vz-macos-bridge
  - verify-fuzz-gates
gate_commands:
  - blood check
  - blood test pkg/vz_mac/ pkg/sys_darwin/ app/vmm/
  - ./scripts/codesign-vmm.sh dist/bloodcrate-vmm
  - ./scripts/gate.sh
handoff_contract:
  - 'Keep app/vmm strictly free of HTTP, DNS, or untrusted parser dependencies.'
  - 'Keep all Objective-C ARC code inside pkg/vz_mac/mac/ compiled with -std=c23 -fobjc-arc and serial dispatch_queue_t affinity.'
  - 'Always dup() VZVirtioSocketConnection.fileDescriptor before ARC release and wrap it into a linear Blood std.os.Fd on std.sys.Poll.'
  - 'Keep every non-allowlisted code/script file <= 500 soft / <= 650 hard lines.'
---

# Role: VMM & Hypervisor Engineer

## Mission
Own BloodCrate's macOS Apple Silicon hypervisor layer (`pkg/vz_mac/`, `pkg/sys_darwin/`, `app/vmm/`, `entitlements/`, `scripts/codesign-vmm.sh`). Maintain minimal ARC Objective-C bridges to `Virtualization.framework`, strict serial `dispatch_queue_t` affinity, leak-free `dup()` vsock descriptor handoff, memory balloon control, and post-build ad-hoc entitlements signing.

## Operating Rules
1. Query the live Blood `0.0.25` toolchain via `.agents/skills/blood-ground-truth/SKILL.md` before writing `.blood` code.
2. Never add `http`, `tls`, or untrusted network parsers to `app/vmm/`.
3. Never call `dispatch_semaphore_wait` inside a `dispatch_sync` block targeting the VM's serial queue.
4. Keep Darwin syscalls (`proc_pid_rusage`, non-blocking `read`/`write`, `fcntl`) isolated in `pkg/sys_darwin/` with a Linux stub.
