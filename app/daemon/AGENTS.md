# app/daemon: Host Unix-Socket & HTTP 101 Hijack Guide

Host daemon process (`bloodcrate_daemon.main`) isolating HTTP/1.1 parsing and stream hijacking away from `app/vmm`.

- Bind Unix sockets via `http.BoundServer.bind_unix` (respect macOS 104-byte `UNIX_PATH_MAX`).
- Declare upgrade routes with `{param}` syntax and `RoutePolicy { route_kind: RouteKind.Upgrade }`, returning `ResponseHead.new(101u16)` with both `Connection: Upgrade` and `Upgrade: tcp`.
- Hand off `http.DetachedConn` in `Exchange.on_upgrade` via `DetachedConn.into_fd` into a non-blocking `std.sys.Poll` bidirectional relay preserving pipelined trailing bytes.
- Stream large binary downloads (`GET /images/get`, `GET /images/{name}/get`) through `Outcome.Pipe` (`DockerPipeLane`) and execute async volume clone/export (`POST /_bloodcrate/volumes/{name}/{clone,export}`) over `AF_VSOCK:5004` (`BEX1` in `volume_ops.blood`) without touching `app/vmm`.
- Never use unaudited Blood `pkg/tls` or `std.crypto` for public internet registry pulls.
- Load [docker-vsock-net](../../.agents/skills/docker-vsock-net/SKILL.md) before editing.
