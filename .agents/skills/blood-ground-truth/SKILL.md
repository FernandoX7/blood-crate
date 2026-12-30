---
name: blood-ground-truth
description: Version-parametric Live-Blood Ground-Truth Protocol covering 3-way toolchain/pin checks, local skill docs, upgrade runbook, syntax, ownership, FFI, concurrency, and security laws. Use before writing or refactoring any .blood code.
---

# Live-Blood Ground-Truth Protocol (Version-Parametric)

LLMs are not pretrained on Blood. Never guess syntax, stdlib names, capability rows, or flags, and never hardcode Blood release numbers in prompts or skills. Always anchor to the `toolchain:` pin in `workspace.blood` and query the live local toolchain before writing `.blood` code.

## Step 0: Mandatory 3-Way Release & Pin Check

Before starting any Blood task or upgrade review, compare all three sources:
1. **Workspace pin:** `toolchain: "<PIN>"` in `workspace.blood` (and matching `package.lock`, CI workflows, and docs).
2. **Host toolchain:** `blood --version` and `blood toolchain list --json`.
3. **Upstream release (when online):** `blood update --check --json`. Note that `blood update --check` inspects the **host default** toolchain rather than `workspace.blood`, so always compare host default against `workspace.blood` too.

Run the automated sensor (use `--offline` or `BLOOD_OFFLINE=1` when offline):

```sh
python3 scripts/check-toolchain.py --check-upstream
```

**Ask First:** Never bump `workspace.blood` or `package.lock` without explicit user approval.

## Step 1: Authoritative Local Ground Truth

Query the live compiler and the installed toolchain skill tree at `~/.blood/toolchains/v<PIN>/share/skill/` (`SKILL.md`, `references/{language,errors,packages,traps}.md`, `std.sig`, `pkg.sig`, `examples/`):

```sh
blood --version
blood guide overview
blood guide std
blood guide ffi
blood guide packages
blood guide concurrency
blood guide traps
blood guide upgrading
blood guide testing
blood guide ui
blood guide perf
blood pkg search <query>
blood map --sig 'std.<mod>.*'
blood show --docs <symbol>
```

## Step 2: Deterministic Toolchain Upgrade Runbook (Ask First)

When a Blood upgrade is explicitly approved:
1. Read `~/.blood/toolchains/v<NEW>/share/migrations/UPGRADE.md` and `api-diff.txt` first (and check intermediate release migration notes when jumping multiple pins).
2. If root manifest schema changed (for example, `Grant { via: [...], source: .Blood | .Git { ... }, caps: [...] }` requiring an explicit `source:`), update `workspace.blood` `Grant` entries first before invoking `<NEW>`.
3. Refresh lockfile pins: `BLOOD_TOOLCHAIN=<NEW> blood pkg update`.
4. Preview, then apply official rewrites:
   ```sh
   BLOOD_TOOLCHAIN=<NEW> blood rewrite --to <NEW> --from <OLD> --allow-dirty
   BLOOD_TOOLCHAIN=<NEW> blood rewrite --to <NEW> --from <OLD> --allow-dirty --apply
   ```
5. Align `ci.yml`, `release.yml`, `README.md`, `docs/release.md`, `docs/stale-claims.txt`, and `Info.plist.in` / Cask `minos`.
6. Verify every gate under the new native toolchain (no `BLOOD_TOOLCHAIN` override):
   - `python3 scripts/check-toolchain.py --check-upstream`
   - `blood check --all-errors` and `blood lint --dead`
   - `./scripts/gate.sh` (includes native `--release --guard` across ALL tests including `std.Tape` fuzz tests)
   - `blood test --asan`, `blood test --ubsan`, `blood test --tsan pkg/ app/vmm/ app/guest_init/ app/daemon/ app/cli/` (Metal `MTLDispatchListApply` is uninstrumented on macOS), and `blood test --release --guard=underflow` (all tests, zero `--skip-tag fuzz`)
   - `./scripts/run-spike-proofs.sh`, `./scripts/verify-e2e.sh`, `./scripts/profile-perf.sh`, and `./scripts/package-macos.sh` (release bundles pin `BLOOD_CPU=apple-m1`).

## Step 3: Core Blood Laws, Traps & Security Bans

1. **Ownership & Borrowing:** Parameters borrow by default; mark mutable/consuming params `mut`/`move` at both declaration and call sites. `let` is mutable by default (never `let mut`).
2. **Linear Resources:** `std.os.Fd`, `http.BoundServer`, `http.DetachedConn`, `http.ServerHandle`, `std.sync.Channel`, `std.sync.Sink`, `Shared<T>`, and `VzVm` are linear and must be consumed on every path (`defer`).
3. **Traps Exit 101:** Integer overflow, bounds checks, and assertions trap immediately (`exit 101`, skipping `defer`). Guard untrusted lengths before arithmetic (`a > limit || b > limit - a`).
4. **Silent Pattern Binding (`#7118`):** `{ CONST }` in struct/variant patterns (`match`, `is`, `let`, `catch`, `quote`) always binds a fresh local variable, NEVER a `const` or unit variant. Write `{ CONST: CONST }` to match a constant.
5. **Strict Dependencies (`#8925`):** Every referenced package must be declared in `package.blood` (`undeclared_dep`), and external `internal/` imports are rejected.
6. **Current Stdlib & Generics:** Use `std.r#test.TempDir` in tests, `std.SecureMap` for HashDoS-safe untrusted keys, `std.sys.Unix.listen_with_mode` for atomic `0600` Unix sockets, `std.sys.Net.send_from` for offset sends without scratch copies, `std.sync.Channel.drain` for batch drains, and `cli.run_as` / `cli.complete` for single-source CLI versioning and shell completions. Add `std.Storable` bounds where generic container/view APIs require them, add `std.Clone` where `std.Vec.filled` / `std.slice.new` require it, and use `Vec<u8>` or `std.bytes.Bytes` for byte buffers (check `api-diff.txt` for renamed or dropped types). `std.Box<T: ?Discard>` + `std.Box.into_inner` supports linear values, service operations allow trailing default arguments, `provide { std.Unsafe, S }` supports combined handlers, and `std.os.UnixPeer.pid()` returns macOS peer PIDs via `LOCAL_PEERPID`.
7. **Native `std.Tape` & Sanitizers:** Fuzz/property tests using `std.Tape` run natively under `--release --guard`, `--release --guard=underflow`, `--asan`, `--ubsan`, and `--tsan` (never pass `--skip-tag fuzz`). Return early immediately after `reject()` or `assume(false)` so non-prop trials skip cleanly instead of trapping.
8. **FFI Return & Concurrency Safety:** Non-C types are forbidden in `extern` returns. Never move linear/non-`Copy` locals into `fork { ... }` and never block `PoolTasks` worker slots on raw C or blocking vsock I/O (drive I/O on `std.sys.Poll`).
9. **Unaudited Crypto & TLS Ban:** Never use or directly depend on unaudited Blood crypto/TLS (`std.crypto`, `std.hash` BLAKE3, `crypto`, `crypto.awslc`, `tls`, `tls.io`, `tls.awslc`, `http.tls`, `bls`, `jwt`, `kzg`, `merkle`, `secp256k1`). Public HTTPS registry pulls run inside the guest via audited Go TLS in `dockerd`/`containerd`.
10. **Lint & Size Discipline:** Name explicit failure variants in `catch` blocks (avoid `catch { _ => () }`), keep zero dead symbols or unwired `pkg/` exports (`blood lint --dead`), and keep every code/script file `<= 500` soft / `<= 650` hard lines.
