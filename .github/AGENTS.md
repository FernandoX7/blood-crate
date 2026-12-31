# .github: CI & Manual Release Workflow Guide

- Run `.github/workflows/ci.yml` on `push` (`main`), `pull_request` (`main`), and `workflow_dispatch` on `macos-15`; keep `.github/workflows/release.yml` strictly `workflow_dispatch`-only permanently (never automatic tag/push triggers for signing/notarization); keep GitHub Actions on Node.js 24-compatible major versions (`checkout@v7`, `upload-artifact@v7`, `download-artifact@v8`).
- Keep `.github/ISSUE_TEMPLATE/{bug_report,feature_request,config}.yml` prefixed with `# SPDX-License-Identifier: MIT OR Apache-2.0`, valid YAML, `blank_issues_enabled: false`, and aligned with enabled repository surfaces; keep `.github/PULL_REQUEST_TEMPLATE.md` synchronized with `AGENTS.md` and `CONTRIBUTING.md`.
- Keep `BLOOD_VERSION` in BOTH `ci.yml` and `release.yml` synchronized with `toolchain` in `workspace.blood` (enforced by `scripts/check-harness.py` and `scripts/check-toolchain.py`).
- Install Blood on `macos-15` runners via SHA-256-verified release archive (`blood-${BLOOD_VERSION}-macos-arm64.tar.gz` + `SHA256SUMS.txt`) and ensure `ld.lld` (`brew install lld`) is on `PATH` for `aarch64-unknown-linux-musl` cross-linking.
- Local `./scripts/gate.sh` and `.githooks/pre-commit` remain authoritative alongside `macos-15` CI.
- Load [verify-fuzz-gates](../.agents/skills/verify-fuzz-gates/SKILL.md) before editing.
