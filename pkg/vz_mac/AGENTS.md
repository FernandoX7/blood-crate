# pkg/vz_mac: Apple Virtualization Bridge Guide

Leaf FFI package wrapping Apple's `Virtualization.framework` in ARC Objective-C (`mac/vz_bridge.m`).

- Compile flags: `c_flags: ["-std=c23", "-fobjc-arc", "-Wall", "-Wextra"]`, `frameworks: ["Virtualization", "Foundation"]`.
- Keep `stub/vz_stub.c` in sync for non-macOS builds.
- Dispatch every `VZVirtualMachine` call on the VM's dedicated serial `dispatch_queue_t`; keep `dispatch_semaphore_wait` outside `dispatch_async` blocks.
- Always `dup(conn.fileDescriptor)` inside `connectToPort:completionHandler:` before ARC releases `VZVirtioSocketConnection`, setting `O_NONBLOCK`, `FD_CLOEXEC`, and `SO_NOSIGPIPE`.
- Load [vz-macos-bridge](../../.agents/skills/vz-macos-bridge/SKILL.md) before editing.
