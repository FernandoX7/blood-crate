#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Reproducibly generates BloodCrate's Liquid Glass icon assets and Retina DMG backdrop from DESIGN.md."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
ROOT = RELEASE_DIR.parent.parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import icon_geometry as ig  # noqa: E402

DESIGN_MD = ROOT / "DESIGN.md"
OUT_ICON_DIR = ROOT / "packaging" / "macos" / "AppIcon.icon"
OUT_CAR = ROOT / "packaging" / "macos" / "Assets.car"
OUT_ICNS = ROOT / "packaging" / "macos" / "AppIcon.icns"
OUT_MENUBAR = ROOT / "packaging" / "macos" / "MenuBarTemplate.pdf"
OUT_TIFF = ROOT / "packaging" / "macos" / "dmg-background.tiff"
DMG_SWIFT = RELEASE_DIR / "render-dmg-bg.swift"

HEX_RE = re.compile(r"^#([0-9A-Fa-f]{6})(?:[0-9A-Fa-f]{2})?$")


def parse_design_colors(path: Path) -> tuple[dict[str, tuple[int, int, int]], dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    b0 = text.find("<!-- TOKENS:COLORS:BEGIN -->")
    b1 = text.find("<!-- TOKENS:COLORS:END -->")
    if b0 < 0 or b1 <= b0:
        raise RuntimeError("DESIGN.md missing COLORS token markers")
    rgb_dark: dict[str, tuple[int, int, int]] = {}
    hex_tokens: dict[str, str] = {}
    for raw in text[b0:b1].splitlines():
        line = raw.strip()
        if not line.startswith("|") or not line.endswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line[1:-1].split("|")]
        if len(cells) < 4 or cells[0].lower() == "token" or set(cells[0]) <= {"-", ":"}:
            continue
        m_dark = HEX_RE.match(cells[1])
        m_light = HEX_RE.match(cells[2])
        if m_dark:
            hd = m_dark.group(1)
            rgb_dark[cells[0]] = (int(hd[0:2], 16), int(hd[2:4], 16), int(hd[4:6], 16))
            hex_tokens[f"dark_{cells[0]}"] = f"#{hd.upper()}"
        if m_light:
            hl = m_light.group(1)
            hex_tokens[f"light_{cells[0]}"] = f"#{hl.upper()}"
    return rgb_dark, hex_tokens


def build_retina_dmg_tiff(
    hex_pal: dict[str, str],
    icns_path: Path,
    out_tiff: Path,
    preview_dir: Path | None = None,
) -> None:
    out_tiff.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bloodcrate-dmg-bg-") as tmp:
        tmp_dir = Path(tmp)
        pal_json = tmp_dir / "palette.json"
        pal_json.write_text(json.dumps(hex_pal, indent=2), encoding="utf-8")
        # Extract high-res icon PNG from AppIcon.icns so the DMG top badge matches the Liquid Glass icon exactly.
        icon_png = tmp_dir / "icon_256.png"
        subprocess.run(
            ["/usr/bin/sips", "-s", "format", "png", "-Z", "256", str(icns_path), "--out", str(icon_png)],
            check=True,
            capture_output=True,
        )
        # Standard @2x suffix ensures tiffutil -cathidpicheck records 72 DPI (1x) + 144 DPI (2x).
        bg1 = tmp_dir / "dmg_bg.png"
        bg2 = tmp_dir / "dmg_bg@2x.png"
        subprocess.run(["/usr/bin/swift", str(DMG_SWIFT), str(pal_json), str(icon_png), str(bg1), str(bg2)], check=True)
        subprocess.run(
            ["/usr/bin/tiffutil", "-cathidpicheck", str(bg1), str(bg2), "-out", str(out_tiff)],
            check=True,
            capture_output=True,
        )
        info = subprocess.run(
            ["/usr/bin/tiffutil", "-info", str(out_tiff)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        if "Image Width: 660 Image Length: 400" not in info or "Resolution: 72, 72" not in info:
            raise RuntimeError("generated TIFF missing 660x400 @ 72 DPI 1x representation")
        if "Image Width: 1320 Image Length: 800" not in info or "Resolution: 144, 144" not in info:
            raise RuntimeError("generated TIFF missing 1320x800 @ 144 DPI @2x Retina representation")
        if preview_dir is not None:
            preview_dir.mkdir(parents=True, exist_ok=True)
            (preview_dir / "dmg_bg_1x.png").write_bytes(bg1.read_bytes())
            (preview_dir / "dmg_bg_2x.png").write_bytes(bg2.read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate BloodCrate AppIcon.icon, Assets.car, AppIcon.icns, MenuBarTemplate.pdf, and dmg-background.tiff."
    )
    parser.add_argument("--icon-bundle", type=Path, default=OUT_ICON_DIR, help="Output .icon bundle path")
    parser.add_argument("--assets-car", type=Path, default=OUT_CAR, help="Output Assets.car path")
    parser.add_argument("--icns", type=Path, default=OUT_ICNS, help="Output .icns path")
    parser.add_argument("--menubar-pdf", type=Path, default=OUT_MENUBAR, help="Output MenuBarTemplate.pdf path")
    parser.add_argument("--tiff", type=Path, default=OUT_TIFF, help="Output Retina .tiff path")
    parser.add_argument("--dmg-only", action="store_true", help="Regenerate only the Retina DMG background TIFF")
    parser.add_argument("--preview-dir", type=Path, default=None, help="Optional dir for visual QA preview PNGs")
    parser.add_argument("--verify-all-modes", type=Path, default=None, help="Export all 6 Liquid Glass modes (gen 26+27)")
    args = parser.parse_args()

    rgb_pal, hex_pal = parse_design_colors(DESIGN_MD)

    if not args.dmg_only:
        ig.write_app_icon_bundle(args.icon_bundle, rgb_pal)
        ig.compile_assets_car(args.icon_bundle, args.assets_car)
        ig.export_icns_from_ictool(args.icon_bundle, args.icns, design_gen=27)
        ig.write_menubar_template_pdf(args.menubar_pdf)
        if args.verify_all_modes is not None:
            ig.export_all_rendition_previews(args.icon_bundle, args.verify_all_modes)

    build_retina_dmg_tiff(hex_pal, args.icns, args.tiff, preview_dir=args.preview_dir)

    print(
        f"[generate-assets] ok: Assets.car={args.assets_car.stat().st_size}B "
        f"AppIcon.icns={args.icns.stat().st_size}B "
        f"MenuBarTemplate.pdf={args.menubar_pdf.stat().st_size}B "
        f"dmg-background.tiff={args.tiff.stat().st_size}B"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
