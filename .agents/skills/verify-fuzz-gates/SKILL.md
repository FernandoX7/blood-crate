---
name: verify-fuzz-gates
description: Authoritative local quality gates, harness drift sensors, Git hooks, CI quota guard, Blood lint --dead, guard tests, and real VM spike proof verification.
---

# Verification, Fuzzing & Quality Gates

Use this skill when modifying `scripts/gate.sh`, `scripts/check-harness.py`, `scripts/run-spike-proofs.sh`, `.githooks/`, `.github/workflows/ci.yml`, or test harnesses.

## Gate Sequence

```sh
python3 scripts/check-harness.py
./scripts/gate.sh
./scripts/run-spike-proofs.sh
```

## Mandatory Checks

1. **Harness Sensors (`scripts/check-harness.py`):** Zero vendor agent files, `AGENTS.md` budgets, valid AAIF skill specs, 5 zero-overlap roles with 100% file ownership, package capability/FFI isolation, `workflow_dispatch`-only private CI, zero em dashes (`U+2014`), zero local home paths, zero private keys, `<= 650` hard line limit, valid YAML, valid relative Markdown links, and zero stale claims.
2. **Blood Verification:** `blood check`, `blood lint --dead` (0 findings, 0 dead symbols, 0 test-only exports), `blood test`, and `blood test --release --guard`.
3. **Platform Builds:** macOS release build + `codesign-vmm.sh` verification for `app/vmm`, macOS build for `app/daemon`, and static `aarch64-unknown-linux-musl` cross-build for `app/guest_init`.
4. **Git Hygiene:** Use atomic Conventional Commits; never pass `--no-verify`.
