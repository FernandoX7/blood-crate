# .github: Private Repository CI Quota Guide

- Keep `.github/workflows/ci.yml` triggered ONLY on `workflow_dispatch` while the repository is private (never `push` or `pull_request`, to avoid burning 10x private macOS runner credits).
- Keep `BLOOD_VERSION` in `ci.yml` synchronized with `toolchain` in `workspace.blood`.
- Local `./scripts/gate.sh` and `.githooks/pre-commit` are the authoritative quality gates.
- Load [verify-fuzz-gates](../.agents/skills/verify-fuzz-gates/SKILL.md) before editing.
