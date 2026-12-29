---
name: vz-macos-bridge
description: Apple Silicon Virtualization.framework ARC Objective-C bridge rules, serial dispatch_queue_t affinity, dup() + SCM_RIGHTS vsock fd handoff, VMM GUI/AppKit isolation, entitlements codesigning, and memory ballooning.
---

# Virtualization.framework macOS Bridge

Use this skill when modifying `pkg/vz_mac/`, `pkg/sys_darwin/`, `app/vmm/`, `entitlements/`, or `scripts/codesign-vmm.sh`.

## Non-Negotiable Invariants

1. **ARC Objective-C Build Flags:** Compile `pkg/vz_mac/mac/vz_bridge.m` with `c_flags: ["-std=c23", "-fobjc-arc", "-Wall", "-Wextra"]` and `frameworks: ["Virtualization", "Foundation"]`. Provide `stub/vz_stub.c` under `linux: Link` for cross-platform workspace checks.
2. **Serial Queue Affinity (Zero Deadlocks):** Construct `VZVirtualMachine` with a dedicated `DISPATCH_QUEUE_SERIAL`. Dispatch every `VZVirtualMachine` call onto that queue. For async completion APIs (`startWithCompletionHandler:`, `connectToPort:completionHandler:`, `stopWithCompletionHandler:`), call `dispatch_async` and wait on `dispatch_semaphore_wait` strictly OUTSIDE the queue block because completion handlers execute ON the same serial queue.
3. **`vsock` FD Ownership via `dup()` & `SCM_RIGHTS`:** Inside `connectToPort:completionHandler:`, immediately call `dup(conn.fileDescriptor)` BEFORE ARC releases `VZVirtioSocketConnection`, apply `O_NONBLOCK`, `FD_CLOEXEC`, and `SO_NOSIGPIPE`, wrap in `std.os.from_raw`, and hand live descriptors to `app/daemon` via Unix `SCM_RIGHTS` so `app/vmm` stays off the data plane.
4. **Strict Process & Framework Isolation:** `app/vmm` must never depend on `http`, `tls`, `dns`, `ws`, `ui`, `ui.app`, `vt`, `bloodcrate_gui`, `bloodcrate_daemon`, or untrusted parsers, and must NEVER link `AppKit`, `Metal`, `QuartzCore`, or `CoreGraphics`. Likewise `app/daemon` and `app/cli` must never link `Virtualization.framework` or `AppKit`. The `NSStatusItem` helper in `pkg/sys_darwin` resolves AppKit dynamically via `libobjc` at runtime.
5. **Codesigning & Footprint:** Always run `./scripts/codesign-vmm.sh dist/bloodcrate-vmm` after building `app/vmm` so `com.apple.security.virtualization` is applied and verified (and never granted to `daemon`, `cli`, or `gui`). Spawn `app/vmm` with `MallocSpaceEfficient=1` to preserve sub-10 MiB idle `phys_footprint`.
6. **Memory Balloon & `init_on_alloc=0`:** Attach `VZVirtioTraditionalMemoryBalloonDeviceConfiguration` and pass `init_on_alloc=0` on the Linux 6.12 guest cmdline so `virtio_balloon` does not fault in untouched pages. Measure both `footprint` and `vmmap -summary` `App-Specific Tag 1` dirty bytes on the child `com.apple.Virtualization.VirtualMachine` XPC process.
