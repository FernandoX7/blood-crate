# pkg/wire: Pure Host-Guest Wire Framing Guide

Pure Blood protocol package (`caps: []`, zero FFI).

- Uses `@derive(bind.Pack)` for `GuestRequest` and `GuestResponse`.
- Wraps payloads in `[WIRE_MAGIC: u32 BE][len: u32 BE][packed bytes]` with `MAX_FRAME_BYTES` (1 MiB) ceiling and `bind.finished` trailing-byte rejection.
- Every framing or schema change requires round-trip, partial-chunk, pipelined, and malformed-input tests in `src/wire_tests.blood`.
- Load [docker-vsock-net](../../.agents/skills/docker-vsock-net/SKILL.md) before editing.
