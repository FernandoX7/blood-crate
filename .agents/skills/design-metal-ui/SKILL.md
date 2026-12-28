---
name: design-metal-ui
description: Design token discipline, DESIGN.md single source of truth, native Metal GUI conventions, and CLI ergonomics for BloodCrate UI and CLI surfaces.
---

# Design, Metal UI & CLI Craft

Use this skill when authoring `DESIGN.md`, CLI (`bcrate`/`bcr`) output formatting, or native Metal GUI code.

## Core Standards

1. **Single Source of Truth:** Once `DESIGN.md` is added, edit visual tokens (color, typography, spacing, motion) only in `DESIGN.md` and run the token sync script (`--write` / `--check`). Never hardcode raw color/spacing literals in UI components.
2. **Zero Hardcoded Strings:** Every user-facing label, CLI status, and error message must route through `pkg/l10n` (backed by `blood-i18n` CLDR catalogs).
3. **Typography & Copy Hygiene:** Never emit em dashes (`U+2014`) anywhere in UI copy, CLI help text, tooltips, or documentation.
4. **Native Responsiveness:** Keep UI threads strictly free of blocking disk, VM, or socket I/O; stream VM/container state updates asynchronously from `app/daemon`.
5. **File Budgets:** Keep UI and CLI modules decomposed cleanly (`<= 500` lines soft / `<= 650` lines hard).
