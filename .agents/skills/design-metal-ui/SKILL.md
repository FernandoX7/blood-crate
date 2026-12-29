---
name: design-metal-ui
description: Design token discipline, DESIGN.md single source of truth, native Metal GUI conventions (ui.Size, on_input_masked, describe_label), terminal hazard escaping, and CLI ergonomics for BloodCrate UI and CLI surfaces.
---

# Design, Metal UI & CLI Craft

Use this skill when authoring `DESIGN.md`, CLI (`bcrate`/`bcr`) output formatting, or native Metal GUI code (`app/gui`).

## Core Standards

1. **Single Source of Truth:** Edit visual tokens (color, typography, spacing, motion) only in `DESIGN.md` and run `python3 scripts/sync-design-tokens.py --write` / `--check`. Never hardcode raw color or spacing literals in UI components.
2. **Zero Hardcoded Strings (Including Accessibility Labels):** Route every user-facing label, CLI status, error message, and `ui.View.describe_label` / `describe_click_label` accessibility description through `pkg/l10n` (`en`/`es` CLDR catalogs verified by `scripts/audit-l10n.py --check`).
3. **Native Metal Efficiency & Input Masking:** Keep the render thread strictly free of blocking disk, VM, or socket I/O; gate idle polling and cosmetic redraws to visible active tabs; use `ui.Size` for window specs and `ui.View.on_input_masked` (selecting only the needed `ui.InputMask.Flag` events) so high-frequency pointer moves and wheel probes do not trigger unnecessary redraws.
4. **CLI Terminal Safety:** Escape all untrusted container, image, machine, snapshot, and daemon display strings with `std.text.escape_term_hazards` before terminal output so ANSI escape sequences, C0/C1 controls, and BiDi overrides cannot spoof terminal output.
5. **Typography & Copy Hygiene:** Never emit em dashes (`U+2014`) anywhere in UI copy, CLI help text, tooltips, accessibility labels, or documentation.
6. **File Budgets & Testing:** Keep UI and CLI modules decomposed cleanly (`<= 500` lines soft / `<= 650` lines hard) and cover interactive behavior with `ui.Scene` / `ui.app.Runner.open_headless` tests.
