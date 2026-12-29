# .github: Private Repository CI Quota Guide

- Keep all `.github/workflows/*.yml` workflows (`ci.yml`, `release.yml`) triggered ONLY on `workflow_dispatch` while the repository is private (never `push`, `pull_request`, or tag-push, to avoid burning 10x private macOS runner credits).
- Keep `BLOOD_VERSION` in BOTH `ci.yml` and `release.yml` synchronized with `toolchain` in `workspace.blood` (enforced by `scripts/check-harness.py` and `scripts/check-toolchain.py`).
- Install Blood on `macos-15` runners via SHA-256-verified release archive (`blood-${BLOOD_VERSION}-macos-arm64.tar.gz` + `SHA256SUMS.txt`) and ensure `ld.lld` (`brew install lld`) is on `PATH` for `aarch64-unknown-linux-musl` cross-linking.
- Local `./scripts/gate.sh` and `.githooks/pre-commit` are the authoritative quality gates.
- Load [verify-fuzz-gates](../.agents/skills/verify-fuzz-gates/SKILL.md) before editing.
