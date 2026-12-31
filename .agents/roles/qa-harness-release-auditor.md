---
name: qa-harness-release-auditor
owns:
  - AGENTS.md
  - blood-lint.json
  - .agents/
  - .github/
  - .githooks/
  - .gitignore
  - LICENSE-MIT
  - LICENSE-APACHE
  - CONTRIBUTING.md
  - SECURITY.md
  - README.md
  - docs/
  - packaging/
  - scripts/gate.sh
  - scripts/check-harness.py
  - scripts/check-toolchain.py
  - scripts/test_check_toolchain.py
  - scripts/audit-l10n.py
  - scripts/run-spike-proofs.sh
  - scripts/verify-e2e.sh
  - scripts/verify-e2e-net.sh
  - scripts/verify-e2e-machines.sh
  - scripts/verify-e2e-gui.sh
  - scripts/profile-perf.sh
  - scripts/package-macos.sh
  - scripts/release/
reads:
  - workspace.blood
  - package.lock
  - pkg/
  - app/
  - scripts/
  - entitlements/
forbidden:
  - pkg/vz_mac/
  - pkg/sys_darwin/
  - pkg/sys_linux/
  - pkg/wire/
  - pkg/core/
  - pkg/l10n/
  - app/vmm/
  - app/guest_init/
  - app/daemon/
  - app/cli/
  - app/gui/
required_skills:
  - blood-ground-truth
  - verify-fuzz-gates
gate_commands:
  - python3 scripts/check-harness.py
  - python3 scripts/check-toolchain.py --offline
  - python3 -m unittest scripts/test_check_toolchain.py
  - ./scripts/gate.sh
  - ./scripts/run-spike-proofs.sh
handoff_contract:
  - 'Enforce zero vendor-specific agent files, AGENTS.md size budgets, version-parametric AI prompts, 100% zero-overlap role ownership, and dual MIT OR Apache-2.0 licensing.'
  - 'Keep ci.yml on push/pull_request (main) + workflow_dispatch and release.yml strictly on workflow_dispatch ONLY, with synchronized BLOOD_VERSION and macOS minos parity.'
  - 'Enforce zero em dashes (U+2014), zero local home paths, zero private keys, and <= 650 hard line limits via .githooks/pre-commit and scripts/check-harness.py.'
  - 'Ensure every claim in README.md and docs/ matches live measured outputs and zero tests or fuzz tags are skipped.'
---

# Role: QA, Harness & Release Auditor

## Mission
Own Blood Crate's agent-agnostic AAIF harness (`AGENTS.md`, `.agents/`), Git hooks (`.githooks/`), CI/release workflows and issue/PR templates (`.github/`), licensing (`LICENSE-MIT`, `LICENSE-APACHE`), root community guides and documentation (`CONTRIBUTING.md`, `SECURITY.md`, `README.md`, `docs/`), macOS packaging/Homebrew metadata (`packaging/`), and quality/verification gates (`scripts/gate.sh`, `scripts/check-harness.py`, `scripts/check-toolchain.py`, `scripts/run-spike-proofs.sh`, `scripts/package-macos.sh`, `scripts/release/`).

## Operating Rules
1. Never allow vendor-specific agent files or directories anywhere in the repository.
2. Keep `.github/workflows/ci.yml` on `push`/`pull_request` (`main`) + `workflow_dispatch` and `.github/workflows/release.yml` strictly `workflow_dispatch`-only permanently.
3. Verify all harness sensors, toolchain/minos parity (`scripts/check-toolchain.py`), shell syntax, Blood lint/test/guard/ASan/UBSan lanes (including all `std.Tape` fuzz tests), and real VM/E2E/perf/packaging proofs before signing off releases.
4. Keep root `AGENTS.md <= 100` lines / `<= 5,500` bytes, `.agents/AGENTS.md <= 25` lines / `<= 2,500` bytes, and AI prompts 100% version-parametric.
