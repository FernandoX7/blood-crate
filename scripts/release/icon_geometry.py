#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Generates BloodCrate's Liquid Glass AppIcon.icon, Assets.car, AppIcon.icns, and MenuBarTemplate.pdf."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

COS30 = math.cos(math.radians(30.0))
SIN30 = 0.5

XCODE_DEV_DIR = Path("/Applications/Xcode.app/Contents/Developer")
ICTOOL_BIN = Path(
    "/Applications/Xcode.app/Contents/Applications/Icon Composer.app"
    "/Contents/Executables/ictool"
)

ALL_RENDITIONS = (
    "Default",
    "Dark",
    "ClearLight",
    "ClearDark",
    "TintedLight",
    "TintedDark",
)

ICNS_SPECS = (
    ("icon_16x16.png", 16, 1),
    ("icon_16x16@2x.png", 16, 2),
    ("icon_32x32.png", 32, 1),
    ("icon_32x32@2x.png", 32, 2),
    ("icon_128x128.png", 128, 1),
    ("icon_128x128@2x.png", 128, 2),
    ("icon_256x256.png", 256, 1),
    ("icon_256x256@2x.png", 256, 2),
    ("icon_512x512.png", 512, 1),
    ("icon_512x512@2x.png", 512, 2),
)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _p3(rgb: tuple[int, int, int], mul: float = 1.0, lift: float = 0.0) -> str:
    """Converts an sRGB DESIGN.md token into a calibrated wide-gamut display-p3 stop string."""
    r = _clamp01((rgb[0] / 255.0) * mul + lift)
    g = _clamp01((rgb[1] / 255.0) * mul + lift)
    b = _clamp01((rgb[2] / 255.0) * mul + lift)
    return f"display-p3:{r:.5f},{g:.5f},{b:.5f},1.00000"


def _p3_mix(
    a: tuple[int, int, int],
    b: tuple[int, int, int],
    t: float,
    mul: float = 1.0,
    lift: float = 0.0,
) -> str:
    t = _clamp01(t)
    r = ((a[0] + (b[0] - a[0]) * t) / 255.0) * mul + lift
    g = ((a[1] + (b[1] - a[1]) * t) / 255.0) * mul + lift
    bl = ((a[2] + (b[2] - a[2]) * t) / 255.0) * mul + lift
    return f"display-p3:{_clamp01(r):.5f},{_clamp01(g):.5f},{_clamp01(bl):.5f},1.00000"


def _iso(cx: float, cy: float, u: float, v: float, w: float) -> tuple[float, float]:
    return (cx + (v - u) * COS30, cy + (u + v) * SIN30 - w)


def _line_intersect(
    p1: tuple[float, float],
    d1: tuple[float, float],
    p2: tuple[float, float],
    d2: tuple[float, float],
) -> tuple[float, float]:
    denom = d1[0] * d2[1] - d1[1] * d2[0]
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / denom
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _rounded_poly_path(pts: list[tuple[float, float]], radii: float | list[float]) -> str:
    n = len(pts)
    rad_list = [float(radii)] * n if isinstance(radii, (int, float)) else [float(r) for r in radii]
    kappa = 0.56
    corners: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    for i in range(n):
        p_prev, p_curr, p_next = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
        v1x, v1y = p_prev[0] - p_curr[0], p_prev[1] - p_curr[1]
        v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
        r = min(rad_list[i], l1 * 0.45, l2 * 0.45)
        p1 = (p_curr[0] + v1x / l1 * r, p_curr[1] + v1y / l1 * r)
        p2 = (p_curr[0] + v2x / l2 * r, p_curr[1] + v2y / l2 * r)
        c1 = (p1[0] + (p_curr[0] - p1[0]) * kappa, p1[1] + (p_curr[1] - p1[1]) * kappa)
        c2 = (p2[0] + (p_curr[0] - p2[0]) * kappa, p2[1] + (p_curr[1] - p2[1]) * kappa)
        corners.append((p1, c1, c2, p2))
    parts = [f"M {corners[0][0][0]:.2f} {corners[0][0][1]:.2f}"]
    for i, (p1, c1, c2, p2) in enumerate(corners):
        if i > 0:
            parts.append(f"L {p1[0]:.2f} {p1[1]:.2f}")
        parts.append(f"C {c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {p2[0]:.2f} {p2[1]:.2f}")
    parts.append("Z")
    return " ".join(parts)


def _rounded_poly_pdf_ops(pts: list[tuple[float, float]], radii: float | list[float], canvas_h: float) -> str:
    """Builds native PDF path operators (y-up coordinate space) matching the exact Bezier fillets."""
    n = len(pts)
    rad_list = [float(radii)] * n if isinstance(radii, (int, float)) else [float(r) for r in radii]
    kappa = 0.56
    corners: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    for i in range(n):
        p_prev, p_curr, p_next = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
        v1x, v1y = p_prev[0] - p_curr[0], p_prev[1] - p_curr[1]
        v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
        r = min(rad_list[i], l1 * 0.45, l2 * 0.45)
        p1 = (p_curr[0] + v1x / l1 * r, p_curr[1] + v1y / l1 * r)
        p2 = (p_curr[0] + v2x / l2 * r, p_curr[1] + v2y / l2 * r)
        c1 = (p1[0] + (p_curr[0] - p1[0]) * kappa, p1[1] + (p_curr[1] - p1[1]) * kappa)
        c2 = (p2[0] + (p_curr[0] - p2[0]) * kappa, p2[1] + (p_curr[1] - p2[1]) * kappa)
        corners.append((p1, c1, c2, p2))

    def fy(y: float) -> float:
        return canvas_h - y

    ops = [f"{corners[0][0][0]:.3f} {fy(corners[0][0][1]):.3f} m"]
    for i, (p1, c1, c2, p2) in enumerate(corners):
        if i > 0:
            ops.append(f"{p1[0]:.3f} {fy(p1[1]):.3f} l")
        ops.append(
            f"{c1[0]:.3f} {fy(c1[1]):.3f} {c2[0]:.3f} {fy(c2[1]):.3f} {p2[0]:.3f} {fy(p2[1]):.3f} c"
        )
    ops.append("h f")
    return "\n".join(ops)


def _hex_vertex(cx: float, cy: float, r: float, k: int) -> tuple[float, float]:
    ang = math.radians(-90.0 + k * 60.0)
    return (cx + r * math.cos(ang), cy + r * math.sin(ang))


def _unit_ray(k: int) -> tuple[float, float]:
    ang = math.radians(-90.0 + k * 60.0)
    return (math.cos(ang), math.sin(ang))


def _cradle_arm_pts(
    cx: float, cy: float, ro: float, ri: float, half_gap: float, center_k: int
) -> list[tuple[float, float]]:
    k_prev = (center_k - 1) % 6
    k_next = (center_k + 1) % 6
    vo_mid = _hex_vertex(cx, cy, ro, center_k)
    vi_mid = _hex_vertex(cx, cy, ri, center_k)
    vo_prev, vo_next = _hex_vertex(cx, cy, ro, k_prev), _hex_vertex(cx, cy, ro, k_next)
    vi_prev, vi_next = _hex_vertex(cx, cy, ri, k_prev), _hex_vertex(cx, cy, ri, k_next)
    eo_prev = (vo_prev[0] - vo_mid[0], vo_prev[1] - vo_mid[1])
    eo_next = (vo_next[0] - vo_mid[0], vo_next[1] - vo_mid[1])
    ei_prev = (vi_prev[0] - vi_mid[0], vi_prev[1] - vi_mid[1])
    ei_next = (vi_next[0] - vi_mid[0], vi_next[1] - vi_mid[1])

    up = _unit_ray(k_prev)
    cut_prev = (cx - up[1] * half_gap, cy + up[0] * half_gap)
    un = _unit_ray(k_next)
    cut_next = (cx + un[1] * half_gap, cy - un[0] * half_gap)

    return [
        _line_intersect(vo_mid, eo_prev, cut_prev, up),
        vo_mid,
        _line_intersect(vo_mid, eo_next, cut_next, un),
        _line_intersect(vi_mid, ei_next, cut_next, un),
        vi_mid,
        _line_intersect(vi_mid, ei_prev, cut_prev, up),
    ]


def _svg_doc(path_d: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">\n'
        f'  <path d="{path_d}" fill="#FFFFFF"/>\n'
        "</svg>\n"
    )


def _grad(c0: str, c1: str, sx: float, sy: float, ex: float, ey: float) -> dict[str, object]:
    return {
        "linear-gradient": [c0, c1],
        "orientation": {"start": {"x": sx, "y": sy}, "stop": {"x": ex, "y": ey}},
    }


def _glass_layer(
    name: str,
    image_name: str,
    light_grad: dict[str, object],
    dark_grad: dict[str, object],
    tinted_gray: float,
) -> dict[str, object]:
    return {
        "name": name,
        "image-name": image_name,
        "glass": True,
        "fill-specializations": [
            {"value": light_grad},
            {"appearance": "dark", "value": dark_grad},
            {"appearance": "tinted", "value": {"solid": f"extended-gray:{tinted_gray:.5f},1.00000"}},
        ],
    }


def write_app_icon_bundle(icon_dir: Path, pal: dict[str, tuple[int, int, int]]) -> None:
    """Writes packaging/macos/AppIcon.icon with CNC-exact vector SVGs and multi-mode icon.json."""
    assets = icon_dir / "Assets"
    if icon_dir.exists():
        shutil.rmtree(icon_dir)
    assets.mkdir(parents=True, exist_ok=True)

    cx, cy = 512.0, 512.0
    ro, ri, lc = 374.0, 248.0, 196.0
    arm_half_gap, core_gap = 25.0, 12.5
    arm_radii = [28.0, 62.0, 28.0, 22.0, 36.0, 22.0]

    for fname, ck in (("cradle-top.svg", 0), ("cradle-right.svg", 2), ("cradle-left.svg", 4)):
        pts = _cradle_arm_pts(cx, cy, ro, ri, arm_half_gap, ck)
        (assets / fname).write_text(_svg_doc(_rounded_poly_path(pts, arm_radii)), encoding="utf-8")

    top_c = [_iso(cx, cy, -lc, -lc, 0), _iso(cx, cy, -lc, -core_gap, 0), _iso(cx, cy, -core_gap, -core_gap, 0), _iso(cx, cy, -core_gap, -lc, 0)]
    left_c = [_iso(cx, cy, 0, -lc, -core_gap), _iso(cx, cy, 0, -core_gap, -core_gap), _iso(cx, cy, 0, -core_gap, -lc), _iso(cx, cy, 0, -lc, -lc)]
    right_c = [_iso(cx, cy, -core_gap, 0, -core_gap), _iso(cx, cy, -lc, 0, -core_gap), _iso(cx, cy, -lc, 0, -lc), _iso(cx, cy, -core_gap, 0, -lc)]

    (assets / "core-top.svg").write_text(_svg_doc(_rounded_poly_path(top_c, [34.0, 22.0, 18.0, 22.0])), encoding="utf-8")
    (assets / "core-left.svg").write_text(_svg_doc(_rounded_poly_path(left_c, [22.0, 18.0, 22.0, 34.0])), encoding="utf-8")
    (assets / "core-right.svg").write_text(_svg_doc(_rounded_poly_path(right_c, [18.0, 22.0, 34.0, 22.0])), encoding="utf-8")

    well_pts = [_hex_vertex(cx, cy, lc - 22.0, k) for k in range(6)]
    (assets / "core-well.svg").write_text(_svg_doc(_rounded_poly_path(well_pts, 38.0)), encoding="utf-8")

    # Derive every color stop cleanly from DESIGN.md obsidian, crimson, and titanium tokens.
    bg_elev, bg_side, bg_win, bg_term = pal["bg_surface_elevated"], pal["bg_sidebar"], pal["bg_window"], pal["bg_terminal"]
    acc_hi, acc, acc_lo = pal["accent_hover"], pal["accent_primary"], pal["accent_pressed"]
    ink, ink_sec, ink_mut = pal["text_primary"], pal["text_secondary"], pal["text_muted"]

    doc: dict[str, object] = {
        "fill-specializations": [
            {"value": _grad(_p3(bg_elev, 1.15), _p3(bg_win, 0.96), 0.5, 0.0, 0.5, 1.0)},
            {"appearance": "dark", "value": _grad(_p3(bg_side, 1.18), _p3(bg_term, 0.88), 0.5, 0.0, 0.5, 1.0)},
        ],
        "groups": [
            {
                "name": "RubyCore",
                "lighting": "individual",
                "specular": True,
                "shadow": {"kind": "layer-color", "opacity": 0.55},
                "translucency-specializations": [
                    {"value": {"enabled": True, "value": 0.26}},
                    {"appearance": "tinted", "value": {"enabled": True, "value": 0.14}},
                ],
                "layers": [
                    _glass_layer(
                        "CoreTop", "core-top.svg",
                        _grad(_p3(acc_hi, 1.12, 0.14), _p3(acc, 1.08), 0.5, 0.0, 0.5, 1.0),
                        _grad(_p3(acc_hi, 1.15, 0.18), _p3(acc, 1.12, 0.02), 0.5, 0.0, 0.5, 1.0),
                        1.00,
                    ),
                    _glass_layer(
                        "CoreRight", "core-right.svg",
                        _grad(_p3(acc, 1.08), _p3(acc_lo, 0.94), 0.7, 0.0, 0.3, 1.0),
                        _grad(_p3(acc, 1.12, 0.02), _p3(acc_lo, 1.00), 0.7, 0.0, 0.3, 1.0),
                        0.92,
                    ),
                    _glass_layer(
                        "CoreLeft", "core-left.svg",
                        _grad(_p3(acc_lo, 1.06), _p3(acc_lo, 0.68), 0.3, 0.0, 0.7, 1.0),
                        _grad(_p3(acc_lo, 1.12), _p3(acc_lo, 0.74), 0.3, 0.0, 0.7, 1.0),
                        0.82,
                    ),
                ],
            },
            {
                "name": "TitaniumCradle",
                "lighting": "individual",
                "specular": True,
                "shadow": {"kind": "neutral", "opacity": 0.48},
                "translucency-specializations": [
                    {"value": {"enabled": True, "value": 0.24}},
                    {"appearance": "tinted", "value": {"enabled": True, "value": 0.38}},
                ],
                "layers": [
                    _glass_layer(
                        "CradleTop", "cradle-top.svg",
                        _grad(_p3(ink, 1.04), _p3_mix(ink, ink_sec, 0.55, 1.03), 0.5, 0.0, 0.5, 1.0),
                        _grad(_p3(ink, 1.05), _p3_mix(ink, ink_sec, 0.50, 1.05), 0.5, 0.0, 0.5, 1.0),
                        0.80,
                    ),
                    _glass_layer(
                        "CradleRight", "cradle-right.svg",
                        _grad(_p3_mix(ink, ink_sec, 0.25, 1.03), _p3_mix(ink_sec, ink_mut, 0.35, 1.06), 0.8, 0.0, 0.2, 1.0),
                        _grad(_p3_mix(ink, ink_sec, 0.20, 1.04), _p3_mix(ink_sec, ink_mut, 0.30, 1.09), 0.8, 0.0, 0.2, 1.0),
                        0.70,
                    ),
                    _glass_layer(
                        "CradleLeft", "cradle-left.svg",
                        _grad(_p3(ink_sec, 1.10), _p3(ink_mut, 1.04), 0.2, 0.0, 0.8, 1.0),
                        _grad(_p3(ink_sec, 1.14), _p3(ink_mut, 1.10), 0.2, 0.0, 0.8, 1.0),
                        0.60,
                    ),
                ],
            },
            {
                "name": "CoreWell",
                "lighting": "combined",
                "specular": False,
                "hidden-specializations": [
                    {"value": False},
                    {"appearance": "tinted", "value": True},
                ],
                "layers": [
                    {
                        "name": "CoreRecess",
                        "image-name": "core-well.svg",
                        "glass": False,
                        "fill-specializations": [
                            {"value": {"solid": _p3(acc_lo, 0.36)}},
                            {"appearance": "dark", "value": {"solid": _p3(acc_lo, 0.44)}},
                        ],
                    }
                ],
            },
        ],
        "supported-platforms": {"squares": ["macOS"]},
    }
    (icon_dir / "icon.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def write_menubar_template_pdf(out_pdf: Path) -> None:
    """Writes a pure 18x18pt vector PDF template glyph echoing BloodCrate's hexagonal vault + core."""
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    size = 18.0
    cx, cy = 9.0, 9.0
    # Bold 18pt-optimized proportions so every channel remains razor-crisp on 1x/2x/3x menu bars.
    ro, ri, lc = 8.15, 5.25, 3.65
    half_gap = 0.72
    arm_r = [0.55, 1.20, 0.55, 0.45, 0.72, 0.45]

    parts = ["0 0 0 rg"]
    for ck in (0, 2, 4):
        pts = _cradle_arm_pts(cx, cy, ro, ri, half_gap, ck)
        parts.append(_rounded_poly_pdf_ops(pts, arm_r, size))

    # Solid rounded hexagonal core cube silhouette inside the vault (bold, zero tiny hairline mud at 18pt).
    core_pts = [_hex_vertex(cx, cy, lc, k) for k in range(6)]
    parts.append(_rounded_poly_pdf_ops(core_pts, 0.95, size))

    stream = ("\n".join(parts) + "\n").encode("ascii")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size:.2f} {size:.2f}] "
            "/Contents 4 0 R /Resources << >> >>\nendobj\n"
        ).encode("ascii"),
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    out_pdf.write_bytes(bytes(out))


def compile_assets_car(icon_dir: Path, out_car: Path) -> None:
    """Compiles AppIcon.icon into Assets.car via Xcode actool (macOS 26/27 Liquid Glass)."""
    if not XCODE_DEV_DIR.is_dir():
        raise RuntimeError(f"Xcode Developer directory not found: {XCODE_DEV_DIR}")
    out_car.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["DEVELOPER_DIR"] = str(XCODE_DEV_DIR)
    with tempfile.TemporaryDirectory(prefix="bloodcrate-actool-") as tmp:
        tmp_dir = Path(tmp)
        partial = tmp_dir / "partial.plist"
        cmd = [
            "/usr/bin/xcrun", "actool", str(icon_dir),
            "--compile", str(tmp_dir),
            "--platform", "macosx", "--minimum-deployment-target", "26.0",
            "--target-device", "mac", "--app-icon", "AppIcon",
            "--include-all-app-icons", "--enable-on-demand-resources", "NO",
            "--output-partial-info-plist", str(partial),
        ]
        subprocess.run(cmd, check=True, env=env, capture_output=True, text=True)
        compiled = tmp_dir / "Assets.car"
        if not compiled.is_file() or compiled.stat().st_size == 0:
            raise RuntimeError("actool completed without producing non-empty Assets.car")
        partial_txt = partial.read_text(encoding="utf-8") if partial.is_file() else ""
        if "<key>CFBundleIconName</key>" not in partial_txt or "<string>AppIcon</string>" not in partial_txt:
            raise RuntimeError("actool partial plist missing CFBundleIconName=AppIcon")
        shutil.copyfile(compiled, out_car)


def _normalize_iconset_8bit_p3(iconset: Path) -> None:
    """Normalizes 16-bit ictool PNGs to 8-bit Display-P3 PNGs for compact, faithful .icns bundles."""
    swift_src = """
import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers
let dir = URL(fileURLWithPath: CommandLine.arguments[1])
for url in try FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil) where url.pathExtension == "png" {
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { continue }
    let cs = img.colorSpace ?? CGColorSpace(name: CGColorSpace.displayP3)!
    guard let ctx = CGContext(data: nil, width: img.width, height: img.height, bitsPerComponent: 8, bytesPerRow: 0, space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { continue }
    ctx.draw(img, in: CGRect(x: 0, y: 0, width: img.width, height: img.height))
    guard let outImg = ctx.makeImage(), let dst = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) else { continue }
    CGImageDestinationAddImage(dst, outImg, nil)
    CGImageDestinationFinalize(dst)
}
"""
    subprocess.run(["/usr/bin/swift", "-", str(iconset)], input=swift_src, text=True, check=True, capture_output=True)


def export_icns_from_ictool(icon_dir: Path, out_icns: Path, design_gen: int = 27) -> None:
    """Exports all 10 macOS iconset sizes via ictool Default rendition and packs AppIcon.icns."""
    if not ICTOOL_BIN.is_file():
        raise RuntimeError(f"Icon Composer ictool not found: {ICTOOL_BIN}")
    out_icns.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bloodcrate-icns-") as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        for fname, pt_size, scale in ICNS_SPECS:
            cmd = [
                str(ICTOOL_BIN), str(icon_dir), "--export-image",
                "--output-file", str(iconset / fname), "--platform", "macOS",
                "--rendition", "Default", "--width", str(pt_size), "--height", str(pt_size),
                "--scale", str(scale), "--design-generation", str(design_gen),
            ]
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        _normalize_iconset_8bit_p3(iconset)
        subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)], check=True, capture_output=True, text=True)


def export_all_rendition_previews(icon_dir: Path, preview_dir: Path) -> None:
    """Exports all 6 macOS Liquid Glass renditions across gen 26 & 27 and small/hero scales."""
    if not ICTOOL_BIN.is_file():
        raise RuntimeError(f"Icon Composer ictool not found: {ICTOOL_BIN}")
    preview_dir.mkdir(parents=True, exist_ok=True)
    for gen in (26, 27):
        for rend in ALL_RENDITIONS:
            for sz in (32, 128, 512):
                out_p = preview_dir / f"gen{gen}_{rend}_{sz}.png"
                cmd = [
                    str(ICTOOL_BIN), str(icon_dir), "--export-image",
                    "--output-file", str(out_p), "--platform", "macOS",
                    "--rendition", rend, "--width", str(sz), "--height", str(sz),
                    "--scale", "1", "--design-generation", str(gen),
                ]
                subprocess.run(cmd, check=True, capture_output=True, text=True)
