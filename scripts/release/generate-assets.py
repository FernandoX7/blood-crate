#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Reproducibly generates BloodCrate AppIcon.icns and Retina dmg-background.tiff from DESIGN.md tokens."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent.parent
DESIGN_MD = ROOT / "DESIGN.md"
OUT_ICNS = ROOT / "packaging" / "macos" / "AppIcon.icns"
OUT_TIFF = ROOT / "packaging" / "macos" / "dmg-background.tiff"

HEX_RE = re.compile(r"^#([0-9A-Fa-f]{6})(?:[0-9A-Fa-f]{2})?$")


def parse_design_colors(path: Path) -> dict[str, tuple[int, int, int]]:
    text = path.read_text(encoding="utf-8")
    b0 = text.find("<!-- TOKENS:COLORS:BEGIN -->")
    b1 = text.find("<!-- TOKENS:COLORS:END -->")
    if b0 < 0 or b1 <= b0:
        raise RuntimeError("DESIGN.md missing COLORS token markers")
    out: dict[str, tuple[int, int, int]] = {}
    for raw in text[b0:b1].splitlines():
        line = raw.strip()
        if not line.startswith("|") or not line.endswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line[1:-1].split("|")]
        if len(cells) < 3 or cells[0].lower() == "token" or set(cells[0]) <= {"-", ":"}:
            continue
        m = HEX_RE.match(cells[1])
        if m:
            h = m.group(1)
            out[cells[0]] = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return out


def write_png(path: Path, width: int, height: int, rgba: bytes | bytearray) -> None:
    stride = width * 4
    raw = bytearray((stride + 1) * height)
    mv = memoryview(rgba)
    dst = memoryview(raw)
    for y in range(height):
        row_off = y * (stride + 1)
        raw[row_off] = 0
        dst[row_off + 1 : row_off + 1 + stride] = mv[y * stride : (y + 1) * stride]

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag)
        crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png)


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[float, float, float]:
    t = clamp(t)
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def blend(dst: tuple[float, float, float, float], src: tuple[float, float, float], alpha: float) -> tuple[float, float, float, float]:
    a = clamp(alpha)
    if a <= 0.0:
        return dst
    out_a = a + dst[3] * (1.0 - a)
    if out_a <= 1e-6:
        return (0.0, 0.0, 0.0, 0.0)
    inv = dst[3] * (1.0 - a)
    return (
        (src[0] * a + dst[0] * inv) / out_a,
        (src[1] * a + dst[1] * inv) / out_a,
        (src[2] * a + dst[2] * inv) / out_a,
        out_a,
    )


def sdf_squircle(px: float, py: float, half: float, power: float = 4.6) -> float:
    ax = abs(px) / half
    ay = abs(py) / half
    d = (ax ** power + ay ** power) ** (1.0 / power)
    return (d - 1.0) * half


def sdf_rounded_box(px: float, py: float, hx: float, hy: float, r: float) -> float:
    qx = abs(px) - (hx - r)
    qy = abs(py) - (hy - r)
    ox = max(qx, 0.0)
    oy = max(qy, 0.0)
    return math.hypot(ox, oy) + min(max(qx, qy), 0.0) - r


def sdf_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    pax, pay = px - ax, py - ay
    bax, bay = bx - ax, by - ay
    denom = bax * bax + bay * bay
    h = clamp((pax * bax + pay * bay) / denom) if denom > 1e-9 else 0.0
    return math.hypot(pax - bax * h, pay - bay * h)


def sdf_convex_poly(px: float, py: float, pts: list[tuple[float, float]]) -> float:
    """Signed distance to a CCW polygon (negative inside, positive outside)."""
    min_d = 1e9
    inside = True
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        cross = ex * (py - y0) - ey * (px - x0)
        if cross < 0.0:
            inside = False
        d = sdf_segment(px, py, x0, y0, x1, y1)
        if d < min_d:
            min_d = d
    return -min_d if inside else min_d


def render_app_icon(size: int, pal: dict[str, tuple[int, int, int]]) -> bytearray:
    bg_win = pal["bg_window"]
    bg_side = pal["bg_sidebar"]
    bg_surf = pal["bg_surface"]
    bg_elev = pal["bg_surface_elevated"]
    border_def = pal["border_default"]
    accent = pal["accent_primary"]
    accent_hi = pal["accent_hover"]
    accent_lo = pal["accent_pressed"]
    ink = pal["text_primary"]
    ink_sec = pal["text_secondary"]

    # Normalized icon coordinates in [-1, 1] (y downward).
    s = size / 2.0
    px_scale = 2.0 / size
    aa = px_scale * 1.15
    sq_half = 0.805

    # Isometric crate vertices (CCW in screen coords where +y is down -> use standard CCW check).
    top_v = (0.0, -0.52)
    rt_v = (0.46, -0.25)
    rb_v = (0.46, 0.27)
    bot_v = (0.0, 0.54)
    lb_v = (-0.46, 0.27)
    lt_v = (-0.46, -0.25)
    ctr_v = (0.0, 0.02)

    # Note: in y-down screen coordinates, cross = ex*(py-y0) - ey*(px-x0) >= 0 means clockwise visually (y-down CCW).
    poly_top = [top_v, rt_v, ctr_v, lt_v]
    poly_left = [lt_v, ctr_v, bot_v, lb_v]
    poly_right = [ctr_v, rt_v, rb_v, bot_v]

    # Shipping container ribs on left face & precision hypervisor slats on right face.
    left_ribs = [
        ((-0.34, -0.09), (-0.34, 0.24)),
        ((-0.23, -0.02), (-0.23, 0.31)),
        ((-0.12, 0.05), (-0.12, 0.38)),
    ]
    right_bars = [
        ((0.11, 0.06), (0.35, -0.08)),
        ((0.11, 0.19), (0.35, 0.05)),
        ((0.11, 0.32), (0.35, 0.18)),
    ]
    top_inner = [(0.0, -0.37), (0.24, -0.23), (0.0, -0.09), (-0.24, -0.23)]

    buf = bytearray(size * size * 4)
    idx = 0
    for yi in range(size):
        ny = (yi + 0.5 - s) / s
        grad_t = clamp((ny + sq_half) / (2.0 * sq_half))
        base_row = lerp_rgb(bg_elev, bg_win, grad_t)
        for xi in range(size):
            nx = (xi + 0.5 - s) / s
            pix = (0.0, 0.0, 0.0, 0.0)

            # Soft outer drop shadow under the macOS squircle.
            d_sh = sdf_squircle(nx, ny - 0.032, sq_half)
            if d_sh < 0.10:
                sh_a = clamp(1.0 - (d_sh + 0.01) / 0.11) ** 2.2 * 0.42
                pix = blend(pix, (0.0, 0.0, 0.0), sh_a)

            # Main dark-graphite macOS squircle body.
            d_sq = sdf_squircle(nx, ny, sq_half)
            if d_sq < aa:
                sq_cov = clamp(0.5 - d_sq / aa)
                # Subtle radial top spotlight and crimson bottom underglow.
                r_top = math.hypot(nx * 0.9, (ny + 0.42) * 1.1)
                glow_top = clamp(1.0 - r_top / 1.15) ** 2.0 * 0.14
                r_bot = math.hypot(nx * 1.1, (ny - 0.25) * 1.2)
                glow_red = clamp(1.0 - r_bot / 0.88) ** 2.0 * 0.20
                cr = base_row[0] + (ink[0] - base_row[0]) * glow_top + (accent[0] - base_row[0]) * glow_red
                cg = base_row[1] + (ink[1] - base_row[1]) * glow_top + (accent[1] - base_row[1]) * glow_red
                cb = base_row[2] + (ink[2] - base_row[2]) * glow_top + (accent[2] - base_row[2]) * glow_red
                pix = blend(pix, (cr, cg, cb), sq_cov)

                # Inner rim bevel stroke (smooth top-to-bottom lighting falloff).
                rim_d = abs(d_sq + 0.012)
                if rim_d < 0.014:
                    rim_falloff = 0.58 - 0.34 * clamp((ny + 0.8) / 1.6)
                    rim_a = clamp(1.0 - rim_d / 0.014) * sq_cov * rim_falloff
                    rim_c = lerp_rgb(ink_sec, border_def, clamp((ny + 0.8) / 1.6))
                    pix = blend(pix, rim_c, rim_a)

                # Isometric crate ambient shadow inside squircle.
                d_c_sh = sdf_convex_poly(nx, ny - 0.06, [top_v, rt_v, rb_v, bot_v, lb_v, lt_v])
                if d_c_sh < 0.14:
                    cs_a = clamp(1.0 - (d_c_sh + 0.01) / 0.15) ** 2.0 * 0.48 * sq_cov
                    pix = blend(pix, (4.0, 5.0, 8.0), cs_a)

                # Top crimson face.
                d_top = sdf_convex_poly(nx, ny, poly_top)
                if d_top < aa:
                    cov = clamp(0.5 - d_top / aa)
                    ft = clamp((ny + 0.52) / 0.54)
                    fc = lerp_rgb(accent_hi, accent, ft)
                    pix = blend(pix, fc, cov)
                    # Subtle inner recessed crate top frame.
                    d_ti = abs(sdf_convex_poly(nx, ny, top_inner))
                    if d_ti < 0.022:
                        pix = blend(pix, (255.0, 232.0, 236.0), clamp(1.0 - d_ti / 0.022) * cov * 0.32)

                # Left deep crimson face with container ribs.
                d_left = sdf_convex_poly(nx, ny, poly_left)
                if d_left < aa:
                    cov = clamp(0.5 - d_left / aa)
                    ft = clamp((ny + 0.25) / 0.79)
                    fc = lerp_rgb(accent, accent_lo, ft)
                    pix = blend(pix, fc, cov)
                    for a_pt, b_pt in left_ribs:
                        dr = sdf_segment(nx, ny, a_pt[0], a_pt[1], b_pt[0], b_pt[1]) - 0.026
                        if dr < aa:
                            pix = blend(pix, (bg_win[0], bg_win[1], bg_win[2]), clamp(0.5 - dr / aa) * cov * 0.52)

                # Right obsidian/steel face with precision horizontal bars.
                d_right = sdf_convex_poly(nx, ny, poly_right)
                if d_right < aa:
                    cov = clamp(0.5 - d_right / aa)
                    ft = clamp((ny + 0.25) / 0.79)
                    fc = lerp_rgb(bg_elev, bg_side, ft)
                    pix = blend(pix, fc, cov)
                    for a_pt, b_pt in right_bars:
                        db = sdf_segment(nx, ny, a_pt[0], a_pt[1], b_pt[0], b_pt[1]) - 0.024
                        if db < aa:
                            pix = blend(pix, (ink[0], ink[1], ink[2]), clamp(0.5 - db / aa) * cov * 0.90)

                # Crisp Y-ridge specular seam highlight on the crate.
                for a_pt, b_pt in ((lt_v, ctr_v), (rt_v, ctr_v), (ctr_v, bot_v)):
                    de = sdf_segment(nx, ny, a_pt[0], a_pt[1], b_pt[0], b_pt[1]) - 0.008
                    if de < aa:
                        pix = blend(pix, (255.0, 255.0, 255.0), clamp(0.5 - de / aa) * 0.34)

                # Crisp subtle outer border around crate silhouette.
                d_out = abs(sdf_convex_poly(nx, ny, [top_v, rt_v, rb_v, bot_v, lb_v, lt_v]))
                if d_out < 0.012:
                    pix = blend(pix, (bg_surf[0] + 40.0, bg_surf[1] + 45.0, bg_surf[2] + 55.0), clamp(1.0 - d_out / 0.012) * 0.32)

            buf[idx] = int(clamp(pix[0], 0.0, 255.0) + 0.5)
            buf[idx + 1] = int(clamp(pix[1], 0.0, 255.0) + 0.5)
            buf[idx + 2] = int(clamp(pix[2], 0.0, 255.0) + 0.5)
            buf[idx + 3] = int(clamp(pix[3] * 255.0, 0.0, 255.0) + 0.5)
            idx += 4
    return buf


def render_dmg_background(width: int, height: int, pal: dict[str, tuple[int, int, int]]) -> bytearray:
    """Renders 600x400 (1x) or 1200x800 (2x) locale-neutral branded DMG background."""
    bg_win = pal["bg_window"]
    bg_surf = pal["bg_surface"]
    bg_elev = pal["bg_surface_elevated"]
    border_def = pal["border_default"]
    accent = pal["accent_primary"]
    accent_hi = pal["accent_hover"]
    accent_sub = pal["accent_subtle"]
    ink = pal["text_primary"]

    scale = width / 600.0
    aa = 1.1 / scale

    # Mini crate emblem centered at (300, 52) in logical 600x400 points.
    em_cx, em_cy, em_r = 300.0, 52.0, 18.0
    em_top = [(em_cx, em_cy - em_r), (em_cx + em_r * 0.88, em_cy - em_r * 0.48), (em_cx, em_cy + em_r * 0.04), (em_cx - em_r * 0.88, em_cy - em_r * 0.48)]
    em_left = [(em_cx - em_r * 0.88, em_cy - em_r * 0.48), (em_cx, em_cy + em_r * 0.04), (em_cx, em_cy + em_r), (em_cx - em_r * 0.88, em_cy + em_r * 0.48)]
    em_right = [(em_cx, em_cy + em_r * 0.04), (em_cx + em_r * 0.88, em_cy - em_r * 0.48), (em_cx + em_r * 0.88, em_cy + em_r * 0.48), (em_cx, em_cy + em_r)]

    buf = bytearray(width * height * 4)
    idx = 0
    for yi in range(height):
        ly = (yi + 0.5) / scale
        grad_t = clamp(ly / 400.0)
        row_bg = lerp_rgb(bg_surf, bg_win, grad_t)
        for xi in range(width):
            lx = (xi + 0.5) / scale
            # Ambient crimson radial glow behind center arrow.
            rc = math.hypot((lx - 300.0) / 240.0, (ly - 196.0) / 160.0)
            glow = clamp(1.0 - rc) ** 2.2 * 0.36
            pix: tuple[float, float, float, float] = (
                row_bg[0] + (accent_sub[0] - row_bg[0]) * glow,
                row_bg[1] + (accent_sub[1] - row_bg[1]) * glow,
                row_bg[2] + (accent_sub[2] - row_bg[2]) * glow,
                1.0,
            )

            # Top brand crimson accent bar (3 pt).
            if ly < 3.5:
                bar_a = clamp(0.5 - (ly - 3.0) / aa)
                bar_c = lerp_rgb(accent, accent_hi, clamp(lx / 600.0))
                pix = blend(pix, bar_c, bar_a)

            # Left and right drop-zone cards aligned with icon centers (165, 198) and (435, 198).
            for cx, is_target in ((165.0, False), (435.0, True)):
                d_card = sdf_rounded_box(lx - cx, ly - 198.0, 82.0, 86.0, 22.0)
                if d_card < aa:
                    cov = clamp(0.5 - d_card / aa)
                    fill = bg_elev if is_target else bg_surf
                    pix = blend(pix, (fill[0], fill[1], fill[2]), cov * 0.72)
                d_ring = abs(d_card) - 1.1
                if d_ring < aa:
                    ring_cov = clamp(0.5 - d_ring / aa)
                    ring_c = accent if is_target else border_def
                    pix = blend(pix, (ring_c[0], ring_c[1], ring_c[2]), ring_cov * (0.68 if is_target else 0.78))

            # Center horizontal arrow (272, 198) -> (328, 198) with chevron head.
            d_shaft = sdf_segment(lx, ly, 272.0, 198.0, 326.0, 198.0) - 3.2
            d_top_a = sdf_segment(lx, ly, 311.0, 183.0, 328.0, 198.0) - 3.2
            d_bot_a = sdf_segment(lx, ly, 311.0, 213.0, 328.0, 198.0) - 3.2
            d_arr = min(d_shaft, d_top_a, d_bot_a)
            if d_arr < 14.0:
                halo = clamp(1.0 - (d_arr + 2.0) / 16.0) ** 2.0 * 0.28
                pix = blend(pix, (accent_hi[0], accent_hi[1], accent_hi[2]), halo)
            if d_arr < aa:
                acov = clamp(0.5 - d_arr / aa)
                ac = lerp_rgb(accent, accent_hi, clamp((lx - 270.0) / 60.0))
                pix = blend(pix, ac, acov)

            # Mini header crate emblem (top center).
            if abs(lx - em_cx) < 22.0 and abs(ly - em_cy) < 22.0:
                dt = sdf_convex_poly(lx, ly, em_top)
                dl = sdf_convex_poly(lx, ly, em_left)
                dr = sdf_convex_poly(lx, ly, em_right)
                if dt < aa:
                    pix = blend(pix, (accent_hi[0], accent_hi[1], accent_hi[2]), clamp(0.5 - dt / aa))
                if dl < aa:
                    pix = blend(pix, (accent[0], accent[1], accent[2]), clamp(0.5 - dl / aa))
                if dr < aa:
                    pix = blend(pix, (ink[0], ink[1], ink[2]), clamp(0.5 - dr / aa) * 0.82)

            buf[idx] = int(clamp(pix[0], 0.0, 255.0) + 0.5)
            buf[idx + 1] = int(clamp(pix[1], 0.0, 255.0) + 0.5)
            buf[idx + 2] = int(clamp(pix[2], 0.0, 255.0) + 0.5)
            buf[idx + 3] = 255
            idx += 4
    return buf


def build_icns(master_png: Path, out_icns: Path) -> None:
    out_icns.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bloodcrate-iconset-") as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        specs = [
            ("icon_16x16.png", 16),
            ("icon_16x16@2x.png", 32),
            ("icon_32x32.png", 32),
            ("icon_32x32@2x.png", 64),
            ("icon_128x128.png", 128),
            ("icon_128x128@2x.png", 256),
            ("icon_256x256.png", 256),
            ("icon_256x256@2x.png", 512),
            ("icon_512x512.png", 512),
            ("icon_512x512@2x.png", 1024),
        ]
        for fname, px in specs:
            dst = iconset / fname
            if px == 1024:
                dst.write_bytes(master_png.read_bytes())
            else:
                subprocess.run(
                    ["/usr/bin/sips", "-z", str(px), str(px), str(master_png), "--out", str(dst)],
                    check=True,
                    capture_output=True,
                )
        subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)], check=True)


def build_retina_tiff(bg_1x: Path, bg_2x: Path, out_tiff: Path) -> None:
    out_tiff.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["/usr/bin/tiffutil", "-cathidpicheck", str(bg_1x), str(bg_2x), "-out", str(out_tiff)],
        check=True,
        capture_output=True,
    )
    info = subprocess.run(
        ["/usr/bin/tiffutil", "-info", str(out_tiff)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    if "Image Width: 600 Image Length: 400" not in info or "Resolution: 72, 72" not in info:
        raise RuntimeError("generated TIFF missing 600x400 @ 72 DPI 1x representation")
    if "Image Width: 1200 Image Length: 800" not in info or "Resolution: 144, 144" not in info:
        raise RuntimeError("generated TIFF missing 1200x800 @ 144 DPI @2x Retina representation")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate BloodCrate AppIcon.icns and dmg-background.tiff.")
    parser.add_argument("--icns", type=Path, default=OUT_ICNS, help="Output .icns path")
    parser.add_argument("--tiff", type=Path, default=OUT_TIFF, help="Output Retina .tiff path")
    parser.add_argument("--preview-dir", type=Path, default=None, help="Optional dir to save preview PNGs")
    args = parser.parse_args()

    pal = parse_design_colors(DESIGN_MD)
    with tempfile.TemporaryDirectory(prefix="bloodcrate-assets-") as tmp:
        tmp_dir = Path(tmp)
        icon_png = tmp_dir / "icon_1024.png"
        # Use standard @2x suffix so tiffutil -cathidpicheck records 72 DPI (1x) + 144 DPI (2x).
        bg1_png = tmp_dir / "dmg_bg.png"
        bg2_png = tmp_dir / "dmg_bg@2x.png"

        write_png(icon_png, 1024, 1024, render_app_icon(1024, pal))
        write_png(bg1_png, 600, 400, render_dmg_background(600, 400, pal))
        write_png(bg2_png, 1200, 800, render_dmg_background(1200, 800, pal))

        build_icns(icon_png, args.icns)
        build_retina_tiff(bg1_png, bg2_png, args.tiff)

        if args.preview_dir is not None:
            args.preview_dir.mkdir(parents=True, exist_ok=True)
            (args.preview_dir / "icon_1024.png").write_bytes(icon_png.read_bytes())
            (args.preview_dir / "dmg_bg_2x.png").write_bytes(bg2_png.read_bytes())

    print(
        f"[generate-assets] wrote {args.icns} ({args.icns.stat().st_size} bytes) "
        f"and {args.tiff} ({args.tiff.stat().st_size} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
