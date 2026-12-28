---
name: i18n-cldr-catalog
description: Localization catalog standards for pkg/l10n and blood-i18n en/es CLDR catalogs with zero hardcoded user-facing strings.
---

# Localization & CLDR Catalogs (`pkg/l10n`)

Use this skill when modifying `pkg/l10n/` or adding localized messages across CLI/daemon/GUI surfaces.

## Invariants

1. **Pure Crate:** Keep `pkg/l10n` at `caps: []` with zero FFI so catalog resolution is deterministic and offline-testable.
2. **Parity Gate:** Every `MessageKey` must exist in both `en` and `es` catalogs with non-empty localized strings.
3. **`blood-i18n` Catalog Audit:** Use `blood-i18n` (`CatalogAudit` with `check_extra_keys`, `check_untranslated`, `check_plural_branches`) and enforce `scripts/audit-l10n.py` in `.githooks/pre-commit` and `./scripts/gate.sh`.
4. **Copy Hygiene:** Keep zero em dashes (`U+2014`) in catalog entries and respect BCP-47 locale negotiation (`es-MX` -> `es`, unknown tags -> `en` fallback).
