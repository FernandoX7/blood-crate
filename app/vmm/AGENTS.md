# app/vmm: Dedicated Minimal Hypervisor Process Guide

Minimal macOS VMM binary (`bloodcrate_vmm.main`).

- **Strict Isolation:** Never add `http`, `tls`, or untrusted HTTP/DNS parsing dependencies to `app/vmm/package.blood`. Blood runtime traps exit immediately (`exit 101`, skipping `defer`).
- Drive serial console and `dup()`'d vsock `std.os.Fd` strictly on `std.sys.Poll` non-blocking loops.
- Verify every accepted Unix control-socket peer via `std.sys.Unix.peer` (`uid()` vs `std.os.current_euid()`, logging macOS `LOCAL_PEERPID` via `pid()` on rejection) fail-closed before reading any `VmmCommand` frame.
- Ad-hoc codesign every built binary with `./scripts/codesign-vmm.sh dist/bloodcrate-vmm` (`com.apple.security.virtualization`).
- Pass `init_on_alloc=0` in default guest cmdline so `virtio_balloon` reclaims without zero-faulting untouched pages.
- Load [vz-macos-bridge](../../.agents/skills/vz-macos-bridge/SKILL.md) before editing.
