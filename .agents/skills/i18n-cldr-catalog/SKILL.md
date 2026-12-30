---
name: i18n-cldr-catalog
description: Localization catalog standards for pkg/l10n and blood-i18n en/es CLDR catalogs with zero hardcoded user-facing or accessibility strings.
---

# Localization & CLDR Catalogs (`pkg/l10n`)

Use this skill when modifying `pkg/l10n/` or adding localized messages or accessibility labels across CLI, daemon, and GUI surfaces.

## Invariants

1. **Pure Crate:** Keep `pkg/l10n` at `caps: []` with zero FFI so catalog resolution is deterministic and offline-testable.
2. **Parity Gate:** Every `MessageKey` must exist in both `en` and `es` catalogs with non-empty localized strings and zero untranslated duplicates (`en == es`).
3. **`blood-i18n` Precompiled Catalog & Sink Audit:** Build `bloodcrate_l10n.L10n.load()` (backed by `i18n.CompiledCatalog`) once per process/AppState and call `format_or_key` directly with stack `[i18n.ArgEntry; 1]` on single-argument and plural hot paths (never re-parse raw catalog JSON or allocate temporary `Vec`/cloned `Locale` per lookup; use `i18n.format_bytes` and `i18n.detect_locale_from_vars`). Enforce strict `CatalogAudit` (`check_extra_keys`, `check_untranslated`, `check_plural_branches`, `check_markup`, `check_disallowed_html_tags`, `check_term_hazards`, `check_placeholder_types`) and `scripts/audit-l10n.py --check` in `.githooks/pre-commit` and `./scripts/gate.sh`. This covers CLI output/errors, HTTP text/error responses, indirect key literals (`docker_json_error`, `Toast.key`, `stage_key`), GUI text/buttons/fields/switches/items, and accessibility sinks (`v.describe_label`, `v.describe_click_label`, `v.describe_heading`).
4. **Copy Hygiene:** Keep zero em dashes (`U+2014`) in catalog entries and respect BCP-47 locale negotiation (`es-MX` -> `es`, unknown tags -> `en` fallback).
