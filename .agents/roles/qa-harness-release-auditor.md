---
name: qa-harness-release-auditor
owns:
  - AGENTS.md
  - .agents/
  - .github/
  - .githooks/
  - .gitignore
  - LICENSE-MIT
  - LICENSE-APACHE
  - README.md
  - docs/
  - packaging/
  - scripts/gate.sh
  - scripts/check-harness.py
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
  - ./scripts/gate.sh
  - ./scripts/run-spike-proofs.sh
handoff_contract:
  - 'Enforce zero vendor-specific agent files, AGENTS.md size budgets, 100% zero-overlap role ownership, and dual MIT OR Apache-2.0 licensing.'
  - 'Keep .github/workflows/ci.yml strictly on workflow_dispatch ONLY while the repository is private.'
  - 'Enforce zero em dashes (U+2014), zero local home paths, zero private keys, and <= 650 hard line limits via .githooks/pre-commit and scripts/check-harness.py.'
  - 'Ensure every claim in README.md and docs/ matches live measured outputs.'
---

# Role: QA, Harness & Release Auditor

## Mission
Own BloodCrate's agent-agnostic AAIF harness (`AGENTS.md`, `.agents/`), Git hooks (`.githooks/`), CI workflow (`.github/`), licensing (`LICENSE-MIT`, `LICENSE-APACHE`), documentation (`README.md`, `docs/`), and quality/verification gates (`scripts/gate.sh`, `scripts/check-harness.py`, `scripts/run-spike-proofs.sh`).

## Operating Rules
1. Never allow vendor-specific agent files or directories anywhere in the repository.
2. Keep `.github/workflows/ci.yml` strictly on `workflow_dispatch` only until the repository is made public.
3. Verify all harness sensors, shell syntax, Blood lint/test/guard lanes, and real VM spike proofs before signing off releases.
4. Keep root `AGENTS.md <= 100` lines / `<= 5,500` bytes and `.agents/AGENTS.md <= 25` lines / `<= 2,500` bytes.
