---
name: vz-macos-bridge
description: Apple Silicon Virtualization.framework ARC Objective-C bridge rules, serial dispatch_queue_t affinity, dup() vsock fd handoff, entitlements codesigning, and memory ballooning.
---

# Virtualization.framework macOS Bridge

Use this skill when modifying `pkg/vz_mac/`, `pkg/sys_darwin/`, `app/vmm/`, `entitlements/`, or `scripts/codesign-vmm.sh`.

## Non-Negotiable Invariants

1. **ARC Objective-C Build Flags:** Compile `pkg/vz_mac/mac/vz_bridge.m` with `c_flags: ["-std=c23", "-fobjc-arc", "-Wall", "-Wextra"]` and `frameworks: ["Virtualization", "Foundation"]`. Provide `stub/vz_stub.c` under `linux: Link` for cross-platform workspace checks.
2. **Serial Queue Affinity (Zero Deadlocks):** Construct `VZVirtualMachine` with a dedicated `DISPATCH_QUEUE_SERIAL`. Dispatch every `VZVirtualMachine` call onto that queue. For async completion APIs (`startWithCompletionHandler:`, `connectToPort:completionHandler:`, `stopWithCompletionHandler:`), call `dispatch_async` and wait on `dispatch_semaphore_wait` strictly OUTSIDE the queue block because completion handlers execute ON the same serial queue.
3. **`vsock` FD Ownership via `dup()`:** Inside `connectToPort:completionHandler:`, immediately call `dup(conn.fileDescriptor)` BEFORE ARC releases `VZVirtioSocketConnection`, apply `O_NONBLOCK`, `FD_CLOEXEC`, and `SO_NOSIGPIPE`, and return the duplicated descriptor to Blood to wrap in `std.os.from_raw`.
4. **Minimal Process Isolation:** `app/vmm` must never depend on `http`, `tls`, or untrusted DNS/JSON parsers.
5. **Codesigning:** Always run `./scripts/codesign-vmm.sh dist/bloodcrate-vmm` after building `app/vmm` so `com.apple.security.virtualization` is applied and verified.
6. **Memory Balloon & `init_on_alloc=0`:** Attach `VZVirtioTraditionalMemoryBalloonDeviceConfiguration` and pass `init_on_alloc=0` on the Linux 6.12 guest cmdline so `virtio_balloon` does not fault in untouched pages. Measure both `footprint` and `vmmap -summary` `App-Specific Tag 1` dirty bytes on the child `com.apple.Virtualization.VirtualMachine` XPC process.
