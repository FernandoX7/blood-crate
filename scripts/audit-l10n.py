#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""BloodCrate blood-i18n catalog & zero-hardcoded-user-string auditor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
L10N_SRC_DIR = ROOT / "pkg" / "l10n" / "src"
AUDIT_DIRS = (ROOT / "app" / "cli" / "src", ROOT / "app" / "daemon" / "src", ROOT / "app" / "gui" / "src")

RAW_STR_RE = re.compile(r'r#"(.*?)"#', re.DOTALL)
L10N_CALL_RE = re.compile(
    r'\b(?:bloodcrate_l10n\.)?(?:t|t1|t2|t3|t_args|format_count)\s*\([^,]+,\s*"([^"]+)"'
)
INDIRECT_KEY_PATTERNS = (
    re.compile(r'\bdocker_json_error\s*\([^,]+,\s*[^,]+,\s*"([^"]+)"'),
    re.compile(r'\bToast\s*\{[^}]*\bkey\s*:\s*"([^"]+)"'),
    re.compile(r'\b(?:bootstrap_stage_key\s*=|stage_key\s*:)\s*"([^"]+)"'),
)
OUTPUT_SINK_RE = re.compile(
    r'\b(?:write_line|print_line|write_err|eprintln|std\.sys\.Stdio\.eprintln|std\.sys\.Stdio\.write_out|lines\.push)\s*\(\s*"([^"]*)"'
)
CLI_ERR_SINK_RE = re.compile(r'\bwrite_cli_err\s*\([^,]+,\s*"([^"]*)"')
HTTP_TEXT_SINK_RE = re.compile(
    r'\bhttp\.Response\.(?:text|ok|error_json)\s*\([^)]*"([^"]+)"\s*\)'
)
GUI_2ARG_SINK_RE = re.compile(
    r'\bv\.(?:text|text_box|button|button_styled|button_box|field|item_styled)\s*\([^,]+,\s*"([^"]+)"'
)
GUI_3ARG_SINK_RE = re.compile(
    r'\b(?:draw_action_btn|draw_status_badge|ui\.kit\.switch)\s*\(\s*mut\s+v\s*,\s*"[^"]*"\s*,\s*"([^"]+)"'
)
GUI_LABEL_SINK_RE = re.compile(
    r'\bv\.(?:label|label_styled|paint_text|describe_label|describe_click_label|describe_heading)\s*\(\s*"([^"]+)"'
)
ALPHA_RE = re.compile(r"[A-Za-z]{2,}")
EM_DASH = "\u2014"

# Exact Docker wire-protocol machine constants that are not localized prose.
PROTOCOL_LITERALS = {"OK", "", "\n", "\r\n", " ", "_", "-"}
# Proper-noun brand titles intentionally identical across locales.
ALLOW_IDENTICAL_KEYS = {"gui.app_title"}


def flatten_json(obj: object, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if not isinstance(obj, dict):
        raise ValueError("catalog root must be a JSON object")
    for k, v in obj.items():
        full = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(flatten_json(v, full))
        elif isinstance(v, str):
            out[full] = v
        else:
            raise ValueError(f"catalog key '{full}' must be string or object")
    return out


def load_catalog(path: Path, errors: list[str]) -> dict[str, str]:
    if not path.is_file():
        errors.append(f"{path.relative_to(ROOT)}: missing catalog source file")
        return {}
    text = path.read_text(encoding="utf-8")
    m = RAW_STR_RE.search(text)
    if not m:
        errors.append(f"{path.relative_to(ROOT)}: missing r#\"...\"# JSON catalog literal")
        return {}
    try:
        parsed = json.loads(m.group(1))
        return flatten_json(parsed)
    except (json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{path.relative_to(ROOT)}: invalid JSON catalog: {exc}")
        return {}


def load_locale_catalogs(lang: str, errors: list[str]) -> dict[str, str]:
    files = sorted(L10N_SRC_DIR.glob(f"catalog_{lang}*.blood"))
    if not files:
        errors.append(f"pkg/l10n/src: missing catalog_{lang}*.blood source files")
        return {}
    merged: dict[str, str] = {}
    for path in files:
        part = load_catalog(path, errors)
        for k, v in part.items():
            if k in merged:
                errors.append(f"{path.relative_to(ROOT)}: duplicate catalog key '{k}'")
            merged[k] = v
    return merged


def audit_catalogs(errors: list[str]) -> set[str]:
    en = load_locale_catalogs("en", errors)
    es = load_locale_catalogs("es", errors)
    if not en or not es:
        return set()

    en_keys = set(en.keys())
    es_keys = set(es.keys())
    missing_es = sorted(en_keys - es_keys)
    extra_es = sorted(es_keys - en_keys)
    if missing_es:
        errors.append(f"pkg/l10n: keys missing in es catalog: {', '.join(missing_es[:10])}")
    if extra_es:
        errors.append(f"pkg/l10n: extra keys in es catalog absent from en: {', '.join(extra_es[:10])}")

    for lang, cat in (("en", en), ("es", es)):
        for k, v in sorted(cat.items()):
            if not v.strip():
                errors.append(f"pkg/l10n ({lang}): key '{k}' has empty translation")
            if EM_DASH in v:
                errors.append(f"pkg/l10n ({lang}): key '{k}' contains forbidden em dash (U+2014)")

    for k in sorted(en_keys & es_keys):
        if k in ALLOW_IDENTICAL_KEYS:
            continue
        if en[k] == es[k] and ALPHA_RE.search(en[k]):
            errors.append(f"pkg/l10n: key '{k}' appears untranslated (en == es)")

    return en_keys & es_keys


def strip_comments(line: str) -> str:
    in_str = False
    esc = False
    for i, ch in enumerate(line):
        if esc:
            esc = False
        elif in_str:
            if ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
            return line[:i]
    return line


def audit_source_tree(valid_keys: set[str], errors: list[str]) -> tuple[int, int]:
    scanned_files = 0
    checked_calls = 0
    for base in AUDIT_DIRS:
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.blood")):
            if path.name.endswith("_tests.blood") or path.name == "tests.blood":
                continue
            scanned_files += 1
            rel = path.relative_to(ROOT)
            raw_lines = path.read_text(encoding="utf-8").splitlines()
            cleaned_lines = [strip_comments(l) for l in raw_lines]
            cleaned_text = "\n".join(cleaned_lines)
            for rx in (L10N_CALL_RE, *INDIRECT_KEY_PATTERNS):
                for m in rx.finditer(cleaned_text):
                    key = m.group(1)
                    if not key:
                        continue
                    checked_calls += 1
                    if key not in valid_keys:
                        lineno = cleaned_text.count("\n", 0, m.start()) + 1
                        errors.append(f"{rel}:{lineno}: unknown l10n catalog key '{key}'")
            for lineno, line in enumerate(cleaned_lines, 1):
                for rx in (OUTPUT_SINK_RE, CLI_ERR_SINK_RE, HTTP_TEXT_SINK_RE, GUI_2ARG_SINK_RE, GUI_3ARG_SINK_RE, GUI_LABEL_SINK_RE):
                    for m in rx.finditer(line):
                        lit = m.group(1)
                        if lit in PROTOCOL_LITERALS:
                            continue
                        if ALPHA_RE.search(lit):
                            errors.append(
                                f"{rel}:{lineno}: hardcoded user-facing string literal \"{lit}\" must route through pkg/l10n"
                            )
    return scanned_files, checked_calls


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit BloodCrate en/es catalogs and zero hardcoded strings.")
    parser.add_argument("--check", action="store_true", help="Fail with exit code 1 on any violation.")
    parser.parse_args()

    errors: list[str] = []
    valid_keys = audit_catalogs(errors)
    scanned_files, checked_calls = audit_source_tree(valid_keys, errors)

    if errors:
        for e in errors:
            print(f"[audit-l10n] error: {e}", file=sys.stderr)
        return 1
    print(
        f"[audit-l10n] ok ({len(valid_keys)} en/es keys in parity, "
        f"{scanned_files} source file(s) scanned, {checked_calls} l10n call(s) verified, 0 hardcoded strings)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
