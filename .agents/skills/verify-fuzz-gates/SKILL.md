---
name: verify-fuzz-gates
description: Authoritative local quality gates, harness and toolchain drift sensors, Git hooks, CI trigger guard, Blood lint --dead, native guard/ASan/UBSan lanes including std.Tape fuzz targets, and live VM/E2E/perf/packaging verification.
---

# Verification, Fuzzing & Quality Gates

Use this skill when modifying `scripts/gate.sh`, `scripts/check-harness.py`, `scripts/check-toolchain.py`, `scripts/run-spike-proofs.sh`, `scripts/verify-e2e*.sh`, `scripts/profile-perf.sh`, `scripts/package-macos.sh`, `.githooks/`, `.github/workflows/*.yml`, or test harnesses.

## Gate Sequence

```sh
python3 scripts/check-harness.py
python3 scripts/check-toolchain.py --check-upstream
./scripts/gate.sh
blood test --asan
blood test --ubsan
blood test --tsan pkg/ app/vmm/ app/guest_init/ app/daemon/ app/cli/
blood test --release --guard=underflow
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
./scripts/profile-perf.sh
./scripts/package-macos.sh
```

## Mandatory Checks

1. **Harness & Toolchain Sensors:**
   - `scripts/check-harness.py`: zero vendor agent files, `AGENTS.md` budgets, valid AAIF skill specs, 5 zero-overlap roles with 100% file ownership, pure `caps: []` & leaf-FFI/VMM isolation, full unaudited crypto/TLS/BLAKE3 ban, public `ci.yml` (`push`/`pull_request` on `main` + `workflow_dispatch`) + strictly `workflow_dispatch`-only `release.yml` with `BLOOD_VERSION` on both, zero em dashes (`U+2014`), zero local home paths, zero private keys, `<= 650` hard line limit, valid YAML/links, zero stale claims, and `DESIGN.md` token sync.
   - `scripts/check-toolchain.py`: exact Blood pin parity (including transitive dependency commit parity and `blood-i18n` `package.blood` vs `package.lock` parity) across `workspace.blood`, `package.lock`, `ci.yml`, `release.yml`, `README.md`, and `docs/release.md`; zero hardcoded `0.0.XX` versions in AI prompts/skills; macOS deployment target (`LSMinimumSystemVersion` / `updater-config.json` / Homebrew Cask / docs) parity; host and optional `--check-upstream` drift reporting (skipped cleanly under `--offline` or `BLOOD_OFFLINE=1`).
   - `scripts/audit-l10n.py --check` and offline Python unit tests (`scripts/test_check_toolchain.py`, `scripts/release/test_*.py`).
2. **Blood Verification (Zero Skipped Fuzz Tags):**
   - `blood check --all-errors`, `blood lint --dead` (0 findings, 0 dead symbols, 0 test-only exports).
   - `blood test` (dev), `blood test --release --guard` (ALL tests including `std.Tape` fuzz tests, never `--skip-tag fuzz`), `blood test --release --guard=underflow`, `blood test --tag fuzz --fuzz 100`, plus `blood test --asan`, `blood test --ubsan`, and `blood test --tsan pkg/ app/vmm/ app/guest_init/ app/daemon/ app/cli/` (Apple's uninstrumented `Metal.framework` `MTLDispatchListApply` triggers a macOS TSan false positive in `ui_metal_render_frame`). Run heavy build/sanitizer/VM lanes sequentially (for example with `BLOOD_JOBS=4` on shared workstations) rather than overlapping them.
3. **Platform Builds & Packaging:**
   - macOS `-O3 --lto thin` builds (`app/vmm`, `app/daemon`, `app/cli`, `app/gui`; release bundles pin `BLOOD_CPU=apple-m1`) + `codesign-vmm.sh` + Mach-O `LC_BUILD_VERSION minos <= Info.plist LSMinimumSystemVersion` verification.
   - Static `aarch64-unknown-linux-musl` cross-build (`app/guest_init`, requires `ld.lld` + `BLOOD_MUSL_SYSROOT`) and `brew style packaging/homebrew/bloodcrate.rb`.
4. **Git Hygiene:** Use atomic Conventional Commits; never pass `--no-verify`.
