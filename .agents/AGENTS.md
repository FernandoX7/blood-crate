# .agents: Agent-Agnostic Harness Index

Blood Crate uses the open **AAIF `AGENTS.md` + `agentskills.io` (`SKILL.md`)** standard across all coding agents with zero vendor-specific files.

## Progressive Disclosure & Maintenance
- **Startup:** Root [AGENTS.md](../AGENTS.md) (`<= 100` lines / `<= 5,500` bytes) and this index (`<= 25` lines / `<= 2,500` bytes) stay ultra-lean.
- **On-Demand:** Load subtree `AGENTS.md` files only inside their package/app, and load `SKILL.md` bodies only when triggers match.
- **Sensors:** `scripts/check-harness.py`, `.githooks/pre-commit`, and `./scripts/gate.sh` enforce vendor bans, size budgets, package boundaries, 100% zero-overlap ownership, CI trigger policy, and [docs/stale-claims.txt](../docs/stale-claims.txt).

## Zero-Overlap Roles (`roles/`)
- [vmm-hypervisor-engineer.md](roles/vmm-hypervisor-engineer.md): `pkg/vz_mac/`, `pkg/sys_darwin/`, `app/vmm/`, `entitlements/`, `scripts/codesign-vmm.sh`
- [guest-kernel-engineer.md](roles/guest-kernel-engineer.md): `pkg/sys_linux/`, `app/guest_init/`, `scripts/vm/`
- [daemon-net-docker-engineer.md](roles/daemon-net-docker-engineer.md): `pkg/wire/`, `pkg/core/`, `app/daemon/`, `workspace.blood`, `package.lock`
- [design-gui-cli-engineer.md](roles/design-gui-cli-engineer.md): `DESIGN.md`, `pkg/l10n/`, `app/cli/`, `app/gui/`, `scripts/sync-design-tokens.py`
- [qa-harness-release-auditor.md](roles/qa-harness-release-auditor.md): root/community/harness/CI/hooks/docs/QA scripts

## On-Demand Skills (`skills/`)
- [blood-ground-truth](skills/blood-ground-truth/SKILL.md) | [vz-macos-bridge](skills/vz-macos-bridge/SKILL.md) | [linux-musl-guest](skills/linux-musl-guest/SKILL.md)
- [docker-vsock-net](skills/docker-vsock-net/SKILL.md) | [design-metal-ui](skills/design-metal-ui/SKILL.md) | [i18n-cldr-catalog](skills/i18n-cldr-catalog/SKILL.md) | [verify-fuzz-gates](skills/verify-fuzz-gates/SKILL.md)
