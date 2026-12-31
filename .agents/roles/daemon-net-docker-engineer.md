---
name: daemon-net-docker-engineer
owns:
  - pkg/wire/
  - pkg/core/
  - app/daemon/
  - workspace.blood
  - package.lock
reads:
  - pkg/l10n/
  - pkg/sys_darwin/
  - docs/architecture.md
forbidden:
  - pkg/vz_mac/
  - pkg/sys_linux/
  - app/vmm/
  - app/guest_init/
  - .github/
  - .githooks/
required_skills:
  - blood-ground-truth
  - docker-vsock-net
  - verify-fuzz-gates
gate_commands:
  - blood check
  - blood test pkg/wire/ pkg/core/ app/daemon/
  - python3 scripts/check-toolchain.py --offline
  - ./scripts/gate.sh
handoff_contract:
  - 'Keep pkg/wire and pkg/core strictly at caps: [] with zero FFI.'
  - 'Drive all Unix-socket HTTP 101 upgrades and stream relays on non-blocking std.sys.Poll reactors without blocking PoolTasks, sanitizing forwarded headers via http.is_valid_request_header.'
  - 'Never use unaudited Blood crypto, TLS, or BLAKE3 (std.crypto, std.hash BLAKE3, crypto, tls, bls, jwt, kzg, merkle, secp256k1) for public registry pulls or security primitives.'
  - 'Keep every code file <= 500 soft / <= 650 hard lines.'
---

# Role: Daemon, Networking & Docker Engine Engineer

## Mission
Own Blood Crate's pure wire protocol (`pkg/wire/`), core VM/runtime config invariants (`pkg/core/`), host daemon (`app/daemon/`), and workspace dependency graph (`workspace.blood`, `package.lock`). Deliver Docker-compatible Unix-socket HTTP/1.1 APIs, backpressured `Outcome.Pipe` streaming (`GET /images/{name}/get`, `GET /containers/{id}/stats`), `Outcome.Upgrade` (`101 Switching Protocols`) hijack handoffs (`DetachedConn`), non-blocking `std.sys.Poll` bidirectional tunnels, host VM/machine activity telemetry (`/_bloodcrate/activity`), BuildKit build history/log endpoints (`/_bloodcrate/builds`), and safe volume clone/export control endpoints (`/_bloodcrate/volumes/{name}/{clone,export}`).

## Operating Rules
1. Follow `.agents/skills/blood-ground-truth/SKILL.md` (Step 0 toolchain check + live `blood` queries against the pinned toolchain in `workspace.blood`) before writing `.blood` code.
2. Guard all untrusted frame/header lengths with overflow-safe bounds checks (`MAX_FRAME_BYTES`) and validate forwarded request headers via `http.is_valid_request_header`.
3. Keep `pkg/wire` and `pkg/core` strictly pure (`caps: []`, zero FFI) and unit-tested across boundary inputs.
4. Keep `workspace.blood` `toolchain:` synchronized with `package.lock` and maintain minimal capability grants (Ask First before bumping the pin or adding capabilities).
