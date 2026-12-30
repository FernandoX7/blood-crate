#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Sync and verify BloodCrate design tokens from DESIGN.md into app/gui/src/tokens.blood."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
DESIGN_DOC = ROOT / "DESIGN.md"
OUT_FILE = ROOT / "app" / "gui" / "src" / "tokens.blood"
GUI_SRC_DIR = ROOT / "app" / "gui" / "src"

HEX_RE = re.compile(r"^#([0-9A-Fa-f]{6})([0-9A-Fa-f]{2})?$")
IDENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
EM_DASH = "\u2014"

RAW_COLOR_PATTERNS = (
    re.compile(r"\bui\.Color\.(?:srgb|from_rgb)\s*\("),
    re.compile(r"\bui\.Color\s*\{\s*r\s*:"),
    re.compile(r"\b0x[0-9A-Fa-f]{6,8}u?32\b"),
)
RAW_METRIC_PATTERNS = (
    re.compile(r"\b(?:gap|radius|border_w|size_pt|line_height|min_w|min_h|opacity|shadow_blur|shadow_dy|shadow_alpha)\s*:\s*-?\d+(?:\.\d+)?\b"),
    re.compile(r"\bui\.Sizing\.Fixed\s*\{\s*pt\s*:\s*\d+(?:\.\d+)?\s*\}"),
    re.compile(r"\bui\.Insets\.(?:all|xy)\s*\(\s*\d+(?:\.\d+)?"),
    re.compile(r"\bui\.Insets\s*\{[^}]*\b(?:left|top|right|bottom)\s*:\s*\d+(?:\.\d+)?\b"),
    re.compile(r"\bui\.Font\.sized\s*\(\s*\d+(?:\.\d+)?"),
)


def extract_section(text: str, section: str) -> list[list[str]]:
    begin = f"<!-- TOKENS:{section}:BEGIN -->"
    end = f"<!-- TOKENS:{section}:END -->"
    i0 = text.find(begin)
    i1 = text.find(end)
    if i0 < 0 or i1 < 0 or i1 <= i0:
        raise ValueError(f"DESIGN.md missing valid marker pair for section {section}")
    block = text[i0 + len(begin) : i1]
    rows: list[list[str]] = []
    for raw in block.splitlines():
        line = raw.strip()
        if not line.startswith("|") or not line.endswith("|"):
            continue
        cells = [c.strip() for c in line[1:-1].split("|")]
        if not cells or cells[0].lower() == "token" or set(cells[0]) <= {"-", ":"}:
            continue
        rows.append(cells)
    if not rows:
        raise ValueError(f"DESIGN.md section {section} contains no token rows")
    return rows


def clean_cell(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == "`" and s[-1] == "`":
        return s[1:-1].strip()
    return s


def parse_hex_rgba(raw: str, label: str) -> tuple[int, int, int, float]:
    m = HEX_RE.match(raw)
    if not m:
        raise ValueError(f"{label}: invalid hex color '{raw}' (expected #RRGGBB or #RRGGBBAA)")
    rgb = m.group(1)
    aa = m.group(2) or "FF"
    r = int(rgb[0:2], 16)
    g = int(rgb[2:4], 16)
    b = int(rgb[4:6], 16)
    a = round(int(aa, 16) / 255.0, 4)
    return r, g, b, a


def srgb_to_lin(c: int) -> float:
    v = c / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def rel_lum(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * srgb_to_lin(rgb[0]) + 0.7152 * srgb_to_lin(rgb[1]) + 0.0722 * srgb_to_lin(rgb[2])


def contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = rel_lum(a), rel_lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def parse_design_md(doc_path: Path) -> tuple[
    list[tuple[str, tuple[int, int, int, float], tuple[int, int, int, float]]],
    list[tuple[str, float]],
    list[tuple[str, int]],
]:
    if not doc_path.is_file():
        raise ValueError(f"missing {doc_path.relative_to(ROOT)}")
    text = doc_path.read_text(encoding="utf-8")
    if EM_DASH in text:
        raise ValueError("DESIGN.md contains forbidden em dash (U+2014)")

    colors: list[tuple[str, tuple[int, int, int, float], tuple[int, int, int, float]]] = []
    color_map: dict[str, tuple[tuple[int, int, int, float], tuple[int, int, int, float]]] = {}
    seen_names: set[str] = set()
    for cells in extract_section(text, "COLORS"):
        if len(cells) < 3:
            raise ValueError(f"DESIGN.md COLORS row malformed: {cells}")
        name = clean_cell(cells[0])
        if not IDENT_RE.match(name) or name in seen_names:
            raise ValueError(f"DESIGN.md invalid/duplicate color token '{name}'")
        seen_names.add(name)
        dark = parse_hex_rgba(clean_cell(cells[1]), f"color.{name}.dark")
        light = parse_hex_rgba(clean_cell(cells[2]), f"color.{name}.light")
        colors.append((name, dark, light))
        color_map[name] = (dark, light)

    # Verify WCAG AA contrast (>= 4.5:1) for primary and secondary inks on window and surface fills.
    for theme_idx, theme_name in ((0, "dark"), (1, "light")):
        for fg_key, bg_key, min_ratio in (
            ("text_primary", "bg_window", 4.5),
            ("text_primary", "bg_surface", 4.5),
            ("text_secondary", "bg_window", 4.5),
            ("text_secondary", "bg_surface", 4.5),
            ("text_on_accent", "accent_primary", 4.5),
            ("text_terminal", "bg_terminal", 7.0),
        ):
            if fg_key in color_map and bg_key in color_map:
                fg = color_map[fg_key][theme_idx][:3]
                bg = color_map[bg_key][theme_idx][:3]
                ratio = contrast_ratio(fg, bg)
                if ratio < min_ratio:
                    raise ValueError(
                        f"DESIGN.md contrast failure ({theme_name}): {fg_key} on {bg_key} is {ratio:.2f}:1 (< {min_ratio}:1)"
                    )

    floats: list[tuple[str, float]] = []
    for sec in ("TYPOGRAPHY", "METRICS", "ELEVATION"):
        for cells in extract_section(text, sec):
            if len(cells) < 2:
                raise ValueError(f"DESIGN.md {sec} row malformed: {cells}")
            name = clean_cell(cells[0])
            if not IDENT_RE.match(name) or name in seen_names:
                raise ValueError(f"DESIGN.md invalid/duplicate numeric token '{name}'")
            seen_names.add(name)
            val = float(clean_cell(cells[1]))
            if val < 0.0:
                raise ValueError(f"DESIGN.md token '{name}' must be non-negative")
            floats.append((name, val))

    motions: list[tuple[str, int]] = []
    for cells in extract_section(text, "MOTION"):
        if len(cells) < 2:
            raise ValueError(f"DESIGN.md MOTION row malformed: {cells}")
        name = clean_cell(cells[0])
        if not IDENT_RE.match(name) or name in seen_names:
            raise ValueError(f"DESIGN.md invalid/duplicate motion token '{name}'")
        seen_names.add(name)
        val = int(clean_cell(cells[1]))
        if val < 0:
            raise ValueError(f"DESIGN.md motion token '{name}' must be non-negative")
        motions.append((name, val))

    return colors, floats, motions


def fmt_f32(v: float) -> str:
    s = f"{v:.4f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return s


def generate_blood(
    colors: list[tuple[str, tuple[int, int, int, float], tuple[int, int, int, float]]],
    floats: list[tuple[str, float]],
    motions: list[tuple[str, int]],
) -> str:
    lines: list[str] = [
        "// SPDX-License-Identifier: MIT OR Apache-2.0",
        "// AUTO-GENERATED FROM DESIGN.md BY scripts/sync-design-tokens.py. DO NOT EDIT BY HAND.",
        "namespace bloodcrate_gui",
        "",
        "@derive(Copy, std.Eq, std.Show)",
        "pub enum ThemeMode {",
        "    Dark,",
        "    Light,",
        "}",
        "",
        "pub fn ui_theme_for(mode: ThemeMode) -> ui.tokens.Theme {",
        "    match mode {",
        "        ThemeMode.Dark => ui.tokens.Theme.Dark,",
        "        ThemeMode.Light => ui.tokens.Theme.Light,",
        "    }",
        "}",
        "",
        "pub struct ThemePalette {",
    ]
    for name, _, _ in colors:
        lines.append(f"    pub {name}: ui.Color,")
    lines.extend([
        "}",
        "",
        "pub fn dark_palette() -> ThemePalette {",
        "    ThemePalette {",
    ])
    for name, (r, g, b, a), _ in colors:
        lines.append(f"        {name}: ui.Color.srgb({r}u8, {g}u8, {b}u8, {fmt_f32(a)}),")
    lines.extend([
        "    }",
        "}",
        "",
        "pub fn light_palette() -> ThemePalette {",
        "    ThemePalette {",
    ])
    for name, _, (r, g, b, a) in colors:
        lines.append(f"        {name}: ui.Color.srgb({r}u8, {g}u8, {b}u8, {fmt_f32(a)}),")
    lines.extend([
        "    }",
        "}",
        "",
        "pub fn palette_for(mode: ThemeMode) -> ThemePalette {",
        "    match mode {",
        "        ThemeMode.Dark => dark_palette(),",
        "        ThemeMode.Light => light_palette(),",
        "    }",
        "}",
        "",
        "pub fn dynamic_srgb_color(r: u8, g: u8, b: u8, a: f32) -> ui.Color {",
        "    ui.Color.srgb(r, g, b, a)",
        "}",
        "",
        "pub fn ansi16_color(pal: ThemePalette, idx: u8) -> ui.Color {",
        "    match idx {",
        "        0u8 => pal.term_ansi_0,",
        "        1u8 => pal.term_ansi_1,",
        "        2u8 => pal.term_ansi_2,",
        "        3u8 => pal.term_ansi_3,",
        "        4u8 => pal.term_ansi_4,",
        "        5u8 => pal.term_ansi_5,",
        "        6u8 => pal.term_ansi_6,",
        "        7u8 => pal.term_ansi_7,",
        "        8u8 => pal.term_ansi_8,",
        "        9u8 => pal.term_ansi_9,",
        "        10u8 => pal.term_ansi_10,",
        "        11u8 => pal.term_ansi_11,",
        "        12u8 => pal.term_ansi_12,",
        "        13u8 => pal.term_ansi_13,",
        "        14u8 => pal.term_ansi_14,",
        "        _ => pal.term_ansi_15,",
        "    }",
        "}",
        "",
    ])
    for name, val in floats:
        lines.append(f"pub const TOK_{name.upper()}: f32 = {fmt_f32(val)}")
    lines.append("")
    for name, val in motions:
        lines.append(f"pub const TOK_{name.upper()}: u64 = {val}u64")
    lines.append("")
    return "\n".join(lines)


def strip_comment(line: str) -> str:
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


def audit_gui_sources(errors: list[str]) -> int:
    if not GUI_SRC_DIR.is_dir():
        return 0
    scanned = 0
    for path in sorted(GUI_SRC_DIR.rglob("*.blood")):
        if path.name == "tokens.blood" or path.name.endswith("_tests.blood"):
            continue
        scanned += 1
        rel = path.relative_to(ROOT)
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = strip_comment(raw)
            for rx in RAW_COLOR_PATTERNS:
                m = rx.search(line)
                if m:
                    errors.append(
                        f"{rel}:{lineno}: raw hardcoded color literal '{m.group(0)}' forbidden (use DESIGN.md palette_for tokens)"
                    )
            for rx in RAW_METRIC_PATTERNS:
                m = rx.search(line)
                if m:
                    errors.append(
                        f"{rel}:{lineno}: raw hardcoded spacing/radius/metric literal '{m.group(0)}' forbidden (use DESIGN.md TOK_* constants)"
                    )
    return scanned


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync or check BloodCrate design tokens from DESIGN.md.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="Regenerate app/gui/src/tokens.blood from DESIGN.md.")
    group.add_argument("--check", action="store_true", help="Verify tokens.blood matches DESIGN.md and zero hardcoded UI literals.")
    args = parser.parse_args()

    try:
        colors, floats, motions = parse_design_md(DESIGN_DOC)
        generated = generate_blood(colors, floats, motions)
    except ValueError as exc:
        print(f"[sync-design-tokens] error: {exc}", file=sys.stderr)
        return 1

    if args.write:
        OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        OUT_FILE.write_text(generated, encoding="utf-8")
        print(
            f"[sync-design-tokens] wrote {OUT_FILE.relative_to(ROOT)} "
            f"({len(colors)} color pairs, {len(floats)} metric/elevation tokens, {len(motions)} motion tokens)"
        )
        return 0

    errors: list[str] = []
    if not OUT_FILE.is_file():
        errors.append(f"{OUT_FILE.relative_to(ROOT)}: missing generated token file (run --write)")
    else:
        existing = OUT_FILE.read_text(encoding="utf-8")
        if existing != generated:
            errors.append(
                f"{OUT_FILE.relative_to(ROOT)}: out of sync with DESIGN.md (run `python3 scripts/sync-design-tokens.py --write`)"
            )
    scanned = audit_gui_sources(errors)
    if errors:
        for e in errors:
            print(f"[sync-design-tokens] error: {e}", file=sys.stderr)
        return 1
    print(
        f"[sync-design-tokens] ok ({len(colors)} dark/light colors, {len(floats)} metrics, "
        f"{len(motions)} motion timings synced; {scanned} GUI source file(s) audited, 0 raw literals)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
