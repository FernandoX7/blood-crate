---
name: design-gui-cli-engineer
owns:
  - DESIGN.md
  - pkg/l10n/
  - app/cli/
  - app/gui/
  - scripts/sync-design-tokens.py
reads:
  - workspace.blood
  - pkg/core/
  - app/daemon/
  - docs/architecture.md
forbidden:
  - pkg/vz_mac/
  - pkg/sys_darwin/
  - pkg/sys_linux/
  - app/vmm/
  - app/guest_init/
  - .github/
required_skills:
  - blood-ground-truth
  - design-metal-ui
  - i18n-cldr-catalog
gate_commands:
  - blood check
  - blood test pkg/l10n/
  - blood test app/cli/
  - python3 scripts/audit-l10n.py --check
  - ./scripts/gate.sh
handoff_contract:
  - 'Keep pkg/l10n strictly at caps: [] with zero FFI and 100% en/es key parity.'
  - 'Maintain single-source-of-truth DESIGN.md tokens and zero hardcoded user-facing strings across CLI and GUI crates.'
  - 'Never emit em dashes (U+2014) in any UI copy, catalog entry, or comment.'
  - 'Keep every non-allowlisted code file <= 500 soft / <= 650 hard lines.'
---

# Role: Design, GUI & CLI Engineer

## Mission
Own BloodCrate's localization catalog (`pkg/l10n/`), CLI (`app/cli/` building `bcrate`/`bcr`), `DESIGN.md` token system, and native Metal GUI surfaces. Ensure crisp English and Spanish localization parity and zero hardcoded user-facing copy.

## Operating Rules
1. Query the live Blood `0.0.25` toolchain via `.agents/skills/blood-ground-truth/SKILL.md` before writing `.blood` code.
2. Keep `pkg/l10n/` pure (`caps: []`, zero FFI) and aligned with `blood-i18n` CLDR catalogs.
3. Follow `.agents/skills/design-metal-ui/SKILL.md` and `.agents/skills/i18n-cldr-catalog/SKILL.md` for all UI and copy changes.
4. Never use em dashes (`U+2014`) in UI strings, catalogs, docs, or comments.
