---
name: blood-ground-truth
description: Mandatory Live-Blood Ground-Truth Protocol for Blood 0.0.25 syntax, stdlib, ownership, FFI, concurrency, and traps. Use before writing or refactoring any .blood code.
---

# Blood 0.0.25 Ground-Truth Protocol

LLMs are not pretrained on Blood `0.0.25`. Never guess syntax, stdlib names, capability rows, or flags. Always query the live local toolchain before writing `.blood` code.

## Mandatory Discovery Commands

```sh
blood --version
blood guide overview
blood guide std
blood guide ffi
blood guide packages
blood guide concurrency
blood guide traps
blood map --sig 'std.<mod>.*'
blood show <symbol>
```

## Core Blood 0.0.25 Laws

1. **Ownership:** Parameters borrow by default; mark mutable/consuming params `mut`/`move` at both declaration and call sites. `let` is mutable by default (no `let mut`).
2. **Linear Resources:** `std.os.Fd`, `http.BoundServer`, `http.DetachedConn`, `http.ServerHandle`, `std.sync.Channel`, `std.sync.Sink`, and `VzVm` are linear and must be consumed on every path (use `defer`).
3. **Traps Exit 101:** Integer overflow, bounds checks, and assertion failures trap immediately (`exit 101`, skipping `defer`). Guard untrusted lengths before adding (`a > limit || b > limit - a`).
4. **Concurrency:** Never move linear/non-`Copy` locals into `fork { ... }`; transfer via `Channel` or pass raw copyable handles safely. Never block `PoolTasks` worker slots on raw C or blocking vsock I/O; drive I/O on `std.sys.Poll`.
5. **Lint Discipline:** Name explicit failure variants in `catch` blocks (avoid `catch { _ => () }`), keep zero dead symbols (`blood lint --dead`), and keep every file `<= 500` soft / `<= 650` hard lines.
