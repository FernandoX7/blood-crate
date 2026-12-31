## Summary

<!-- Briefly describe what this pull request changes and why. -->

Fixes #

## Verification & Hygiene Checklist

- [ ] Followed `AGENTS.md` (and any relevant nested `AGENTS.md` / `.agents/roles/` ownership boundaries), including zero vendor-specific agent files and `AGENTS.md` line/byte budgets.
- [ ] Queried live Blood `0.0.28` ground truth (`blood guide`, `blood map --sig`, `blood show --docs`) before writing or editing Blood code, and preserved `caps: []` / `app/vmm` isolation and zero unaudited Blood crypto/TLS.
- [ ] Used two-word `Blood Crate` in all user-facing prose (preserving exact bundle/artifact identifiers like `BloodCrate.app` and `bcrate`).
- [ ] Emitted zero em dashes (`U+2014`), zero local home paths, zero competitor trademarks, zero private keys, and included `SPDX-License-Identifier: MIT OR Apache-2.0` headers on all source, script, hook, and YAML files.
- [ ] Kept all modified code/script/test files within `<= 500` soft / `<= 650` hard lines.
- [ ] Maintained 100% `en`/`es` `blood-i18n` localization parity (`python3 scripts/audit-l10n.py --check`) if user-facing CLI or GUI copy changed.
- [ ] Kept `DESIGN.md` tokens in sync (`python3 scripts/sync-design-tokens.py --check`) with zero hardcoded UI literals if styling or tokens changed.
- [ ] Verified locally with `BLOOD_JOBS=4 ./scripts/gate.sh` and `python3 scripts/check-toolchain.py --offline` (zero skipped tests or fuzz tags).
