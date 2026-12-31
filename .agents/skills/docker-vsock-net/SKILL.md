---
name: docker-vsock-net
description: Pure wire framing with bind.Pack, Docker Unix-socket HTTP/1.1 BoundServer.bind_unix, request header validation, Outcome.Upgrade (101 Switching Protocols) DetachedConn hijack, and Poll relays.
---

# Docker Unix Socket, HTTP 101 Hijack & vsock Wire

Use this skill when modifying `pkg/wire/`, `pkg/core/`, or `app/daemon/`.

## Wire Protocol (`pkg/wire`)

- Keep `pkg/wire` and `pkg/core` strictly `caps: []` with zero FFI.
- Derive `bind.Pack` on RPC enums (`GuestRequest`, `GuestResponse`) and wrap payloads in `[magic: u32 BE][len: u32 BE][packed payload]` capped at `MAX_FRAME_BYTES` (1 MiB).
- Always reject bad magic, oversized lengths, truncated payloads, and trailing garbage (`bind.finished`).

## Unix-Socket HTTP 101 Hijack & Proxy (`app/daemon`)

1. **Socket Path Limit & Atomic `0600` Permissions:** macOS `UNIX_PATH_MAX` is 104 bytes; keep Unix socket paths short (especially in tests). Bind daemon and VMM Unix listeners atomically with `std.sys.Unix.listen_with_mode(path, backlog, 0o600u32)` + `http.BoundServer.from_listener`, and verify `std.sys.Unix.peer(fd)?.uid() == std.os.current_euid()` fail-closed on privileged upgrade and SSH-agent sockets.
2. **Router Syntax:** Blood `pkg/http` `RouterBuilder` uses `{param}` syntax (for example `/v1.45/containers/{id}/attach`) and `RoutePolicy { route_kind: RouteKind.Upgrade }`.
3. **Header Sanitization:** Validate forwarded request headers with `http.is_valid_request_header(name, val)` so malformed RFC 9110 syntax, CRLF injection, or smuggled framing headers are dropped while preserving `Connection: Upgrade` and `Upgrade: tcp` on upgrade paths (`keep_upgrade: true`).
4. **101 Response Headers:** Always set both `Connection: Upgrade` and `Upgrade: tcp` on `ResponseHead.new(101u16)` before returning `Outcome.Upgrade { head }`.
5. **DetachedConn, Zero-Copy Sends, Pipe Reactors & Activity/BuildKit Control Routes:** Unpack `DetachedConn.into_fd(move detached)` inside `Exchange.on_upgrade` to retrieve `(std.os.Fd, std.bytes.Bytes)` preserving early pipelined bytes, use `std.sys.Net.send_from` for offset sends without scratch copies, and drive all hijacked upgrades and `Outcome.Pipe` streams (including `GET /containers/{id}/stats`, which must close its upstream vsock stream promptly when the client disconnects so zero idle streams persist) on dedicated non-blocking `std.sys.Poll` reactors without blocking `PoolTasks`. Route host VM/machine activity snapshots (`GET /_bloodcrate/activity`) through `MachineActorOp.ActivitySnapshot` (so FFI `proc_pid_rusage` stays outside `shareable` HTTP worker handlers) and sanitize all BuildKit history/log endpoints (`GET /_bloodcrate/builds`, `GET /_bloodcrate/builds/{id}/logs`) with strict ref validation and terminal hazard escaping.
6. **Unaudited Crypto & TLS Ban:** Never use or directly depend on unaudited Blood crypto/TLS/BLAKE3 (`std.crypto`, `std.hash` BLAKE3, `crypto`, `crypto.awslc`, `tls`, `tls.io`, `tls.awslc`, `http.tls`, `bls`, `jwt`, `kzg`, `merkle`, `secp256k1`). Public HTTPS registry pulls execute inside the guest via audited Go TLS in `dockerd`/`containerd`.
