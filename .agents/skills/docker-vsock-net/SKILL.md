---
name: docker-vsock-net
description: Pure wire framing with bind.Pack, Docker Unix-socket HTTP/1.1 BoundServer.bind_unix, Outcome.Upgrade (101 Switching Protocols) DetachedConn hijack, and Poll relays.
---

# Docker Unix Socket, HTTP 101 Hijack & vsock Wire

Use this skill when modifying `pkg/wire/`, `pkg/core/`, or `app/daemon/`.

## Wire Protocol (`pkg/wire`)

- Keep `pkg/wire` and `pkg/core` strictly `caps: []` with zero FFI.
- Derive `bind.Pack` on RPC enums (`GuestRequest`, `GuestResponse`) and wrap payloads in `[magic: u32 BE][len: u32 BE][packed payload]` capped at `MAX_FRAME_BYTES` (1 MiB).
- Always reject bad magic, oversized lengths, truncated payloads, and trailing garbage (`bind.finished`).

## Unix-Socket HTTP 101 Hijack (`app/daemon`)

1. **Socket Path Limit:** macOS `UNIX_PATH_MAX` is 104 bytes; keep Unix socket paths short (especially in tests).
2. **Router Syntax:** Blood `pkg/http` `RouterBuilder` uses `{param}` syntax (for example `/v1.45/containers/{id}/attach`) and `RoutePolicy { route_kind: RouteKind.Upgrade }`.
3. **101 Response Headers:** Always set both `Connection: Upgrade` and `Upgrade: tcp` on `ResponseHead.new(101u16)` before returning `Outcome.Upgrade { head }`.
4. **DetachedConn Handoff:** Inside `Exchange.on_upgrade`, unpack `DetachedConn.into_fd(move detached)` to retrieve `(std.os.Fd, std.bytes.Bytes)` preserving any early pipelined bytes, transfer cleanly to a dedicated non-blocking `std.sys.Poll` bidirectional relay task, and close immediately if the handoff channel is closed.
5. **TLS Security Rule:** Never use unaudited Blood `pkg/tls` or `std.crypto` for public internet registry pulls.
