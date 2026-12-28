#!/usr/bin/env swift
// SPDX-License-Identifier: MIT OR Apache-2.0
// Native CoreGraphics + CoreText Retina DMG installer canvas renderer for BloodCrate (660x400 @1x / 1320x800 @2x).
// Uses DESIGN.md daylight porcelain-platinum studio tokens so macOS Finder's black custom-backdrop labels stay WCAG AAA.

import Foundation
import CoreGraphics
import CoreText
import ImageIO
import UniformTypeIdentifiers

struct Palette: Decodable {
    let light_bg_window: String
    let light_bg_sidebar: String
    let light_bg_surface: String
    let light_bg_surface_elevated: String
    let light_border_subtle: String
    let light_border_default: String
    let light_accent_primary: String
    let light_accent_hover: String
    let light_accent_subtle: String
    let light_text_primary: String
    let light_text_secondary: String
    let light_text_muted: String
    let dark_bg_surface_elevated: String
    let dark_bg_window: String
    let dark_accent_hover: String
    let dark_accent_primary: String
    let dark_accent_pressed: String
    let dark_text_primary: String
    let dark_text_secondary: String
    let dark_text_muted: String
}

let srgb = CGColorSpace(name: CGColorSpace.sRGB)!

func cgColor(_ hex: String, alpha: CGFloat = 1.0) -> CGColor {
    let clean = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
    var val: UInt64 = 0
    Scanner(string: String(clean.prefix(6))).scanHexInt64(&val)
    let r = CGFloat((val >> 16) & 0xFF) / 255.0
    let g = CGFloat((val >> 8) & 0xFF) / 255.0
    let b = CGFloat(val & 0xFF) / 255.0
    return CGColor(colorSpace: srgb, components: [r, g, b, alpha])!
}

func black(_ alpha: CGFloat) -> CGColor {
    CGColor(colorSpace: srgb, components: [0.0, 0.0, 0.0, alpha])!
}

func white(_ alpha: CGFloat) -> CGColor {
    CGColor(colorSpace: srgb, components: [1.0, 1.0, 1.0, alpha])!
}

func roundedRectPath(_ rect: CGRect, radius: CGFloat) -> CGPath {
    CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
}

func hexVertex(cx: CGFloat, cy: CGFloat, r: CGFloat, k: Int) -> CGPoint {
    let ang = (-90.0 + Double(k) * 60.0) * .pi / 180.0
    return CGPoint(x: cx + r * CGFloat(cos(ang)), y: cy + r * CGFloat(sin(ang)))
}

func lineIntersect(_ p1: CGPoint, _ d1: CGPoint, _ p2: CGPoint, _ d2: CGPoint) -> CGPoint {
    let denom = d1.x * d2.y - d1.y * d2.x
    let t = ((p2.x - p1.x) * d2.y - (p2.y - p1.y) * d2.x) / denom
    return CGPoint(x: p1.x + t * d1.x, y: p1.y + t * d1.y)
}

func roundedPolyPath(_ pts: [CGPoint], radii: [CGFloat]) -> CGPath {
    let path = CGMutablePath()
    let n = pts.count
    let kappa: CGFloat = 0.56
    var corners: [(CGPoint, CGPoint, CGPoint, CGPoint)] = []
    for i in 0..<n {
        let pPrev = pts[(i - 1 + n) % n]
        let pCurr = pts[i]
        let pNext = pts[(i + 1) % n]
        let v1 = CGPoint(x: pPrev.x - pCurr.x, y: pPrev.y - pCurr.y)
        let v2 = CGPoint(x: pNext.x - pCurr.x, y: pNext.y - pCurr.y)
        let l1 = hypot(v1.x, v1.y)
        let l2 = hypot(v2.x, v2.y)
        let r = min(radii[i], l1 * 0.45, l2 * 0.45)
        let p1 = CGPoint(x: pCurr.x + v1.x / l1 * r, y: pCurr.y + v1.y / l1 * r)
        let p2 = CGPoint(x: pCurr.x + v2.x / l2 * r, y: pCurr.y + v2.y / l2 * r)
        let c1 = CGPoint(x: p1.x + (pCurr.x - p1.x) * kappa, y: p1.y + (pCurr.y - p1.y) * kappa)
        let c2 = CGPoint(x: p2.x + (pCurr.x - p2.x) * kappa, y: p2.y + (pCurr.y - p2.y) * kappa)
        corners.append((p1, c1, c2, p2))
    }
    path.move(to: corners[0].0)
    for i in 0..<n {
        let (p1, c1, c2, p2) = corners[i]
        if i > 0 { path.addLine(to: p1) }
        path.addCurve(to: p2, control1: c1, control2: c2)
    }
    path.closeSubpath()
    return path
}

func drawBrandBadge(_ ctx: CGContext, cx: CGFloat, cy: CGFloat, size: CGFloat, pal: Palette) {
    // Crisp dark-obsidian squircle badge echoing BloodCrate.app icon beside the top wordmark.
    let badgeRect = CGRect(x: cx - size * 0.5, y: cy - size * 0.5, width: size, height: size)
    let badgePath = roundedRectPath(badgeRect, radius: size * 0.24)
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -1.2), blur: 3.5, color: black(0.18))
    ctx.addPath(badgePath)
    ctx.setFillColor(cgColor(pal.dark_bg_window))
    ctx.fillPath()
    ctx.restoreGState()

    ctx.saveGState()
    ctx.addPath(badgePath)
    ctx.clip()
    let bgG = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.dark_bg_surface_elevated), cgColor(pal.dark_bg_window)] as CFArray,
        locations: [0, 1]
    )!
    ctx.drawLinearGradient(bgG, start: CGPoint(x: cx, y: badgeRect.minY), end: CGPoint(x: cx, y: badgeRect.maxY), options: [])

    let radius = size * 0.38
    let ro = radius
    let ri = radius * (248.0 / 374.0)
    let lc = radius * (196.0 / 374.0)
    let halfGap = radius * (25.0 / 374.0)
    let coreGap = radius * (12.5 / 374.0)
    let cos30 = CGFloat(cos(Double.pi / 6.0))

    func iso(_ u: CGFloat, _ v: CGFloat, _ w: CGFloat) -> CGPoint {
        CGPoint(x: cx + (v - u) * cos30, y: cy + (u + v) * 0.5 - w)
    }

    let armRadii = [28.0, 62.0, 28.0, 22.0, 36.0, 22.0].map { radius * CGFloat($0 / 374.0) }
    let armColors = [
        (cgColor(pal.dark_text_primary), cgColor(pal.dark_text_secondary)),
        (cgColor(pal.dark_text_primary, alpha: 0.90), cgColor(pal.dark_text_muted)),
        (cgColor(pal.dark_text_secondary), cgColor(pal.dark_text_muted, alpha: 0.90)),
    ]
    for (idx, ck) in [0, 2, 4].enumerated() {
        let kPrev = (ck + 5) % 6
        let kNext = (ck + 1) % 6
        let voMid = hexVertex(cx: cx, cy: cy, r: ro, k: ck)
        let viMid = hexVertex(cx: cx, cy: cy, r: ri, k: ck)
        let voPrev = hexVertex(cx: cx, cy: cy, r: ro, k: kPrev)
        let voNext = hexVertex(cx: cx, cy: cy, r: ro, k: kNext)
        let viPrev = hexVertex(cx: cx, cy: cy, r: ri, k: kPrev)
        let viNext = hexVertex(cx: cx, cy: cy, r: ri, k: kNext)
        let angP = (-90.0 + Double(kPrev) * 60.0) * .pi / 180.0
        let angN = (-90.0 + Double(kNext) * 60.0) * .pi / 180.0
        let up = CGPoint(x: CGFloat(cos(angP)), y: CGFloat(sin(angP)))
        let un = CGPoint(x: CGFloat(cos(angN)), y: CGFloat(sin(angN)))
        let cutP = CGPoint(x: cx - up.y * halfGap, y: cy + up.x * halfGap)
        let cutN = CGPoint(x: cx + un.y * halfGap, y: cy - un.x * halfGap)
        let pts = [
            lineIntersect(voMid, CGPoint(x: voPrev.x - voMid.x, y: voPrev.y - voMid.y), cutP, up),
            voMid,
            lineIntersect(voMid, CGPoint(x: voNext.x - voMid.x, y: voNext.y - voMid.y), cutN, un),
            lineIntersect(viMid, CGPoint(x: viNext.x - viMid.x, y: viNext.y - viMid.y), cutN, un),
            viMid,
            lineIntersect(viMid, CGPoint(x: viPrev.x - viMid.x, y: viPrev.y - viMid.y), cutP, up),
        ]
        let p = roundedPolyPath(pts, radii: armRadii)
        ctx.saveGState()
        ctx.addPath(p)
        ctx.clip()
        let g = CGGradient(colorsSpace: srgb, colors: [armColors[idx].0, armColors[idx].1] as CFArray, locations: [0, 1])!
        ctx.drawLinearGradient(g, start: CGPoint(x: cx, y: cy - ro), end: CGPoint(x: cx, y: cy + ro), options: [])
        ctx.restoreGState()
    }

    let cRad = [34.0, 22.0, 18.0, 22.0].map { radius * CGFloat($0 / 374.0) }
    let facets: [([CGPoint], [CGFloat], CGColor, CGColor)] = [
        ([iso(-lc, -lc, 0), iso(-lc, -coreGap, 0), iso(-coreGap, -coreGap, 0), iso(-coreGap, -lc, 0)],
         cRad, cgColor(pal.dark_accent_hover), cgColor(pal.dark_accent_primary)),
        ([iso(-coreGap, 0, -coreGap), iso(-lc, 0, -coreGap), iso(-lc, 0, -lc), iso(-coreGap, 0, -lc)],
         [cRad[2], cRad[1], cRad[0], cRad[3]], cgColor(pal.dark_accent_primary), cgColor(pal.dark_accent_pressed)),
        ([iso(0, -lc, -coreGap), iso(0, -coreGap, -coreGap), iso(0, -coreGap, -lc), iso(0, -lc, -lc)],
         [cRad[1], cRad[2], cRad[3], cRad[0]], cgColor(pal.dark_accent_pressed), cgColor("#7E1222")),
    ]
    for (pts, rads, c0, c1) in facets {
        let p = roundedPolyPath(pts, radii: rads)
        ctx.saveGState()
        ctx.addPath(p)
        ctx.clip()
        let g = CGGradient(colorsSpace: srgb, colors: [c0, c1] as CFArray, locations: [0, 1])!
        ctx.drawLinearGradient(g, start: CGPoint(x: cx, y: cy - lc), end: CGPoint(x: cx, y: cy + lc), options: [])
        ctx.restoreGState()
    }
    ctx.restoreGState()
}

func makeTextLine(_ text: String, size: CGFloat, weight: CGFloat, color: CGColor, kern: CGFloat = 0.0) -> CTLine {
    let traits: [CFString: Any] = [kCTFontWeightTrait: weight]
    let desc = CTFontDescriptorCreateWithAttributes([
        kCTFontNameAttribute: ".AppleSystemUIFont" as CFString,
        kCTFontTraitsAttribute: traits as CFDictionary,
    ] as CFDictionary)
    let font = CTFontCreateWithFontDescriptor(desc, size, nil)
    let attrs: [CFString: Any] = [
        kCTFontAttributeName: font,
        kCTForegroundColorAttributeName: color,
        kCTKernAttributeName: kern,
    ]
    let attrStr = CFAttributedStringCreate(nil, text as CFString, attrs as CFDictionary)!
    return CTLineCreateWithAttributedString(attrStr)
}

func drawTextTopDown(_ ctx: CGContext, line: CTLine, x: CGFloat, baselineY: CGFloat) {
    ctx.saveGState()
    ctx.translateBy(x: x, y: baselineY)
    ctx.scaleBy(x: 1.0, y: -1.0)
    ctx.textPosition = .zero
    CTLineDraw(line, ctx)
    ctx.restoreGState()
}

func applyAntiBandingDither(data: UnsafeMutablePointer<UInt8>, width: Int, height: Int) {
    let bayer: [Int] = [
        -2,  1, -1,  2,
         2, -1,  1, -2,
        -1,  2, -2,  1,
         1, -2,  2, -1,
    ]
    for y in 0..<height {
        let rowOff = y * width
        let by = (y & 3) << 2
        for x in 0..<width {
            let delta = bayer[by | (x & 3)] / 2
            let off = (rowOff + x) * 4
            for c in 0..<3 {
                let v = Int(data[off + c]) + delta
                data[off + c] = UInt8(max(0, min(255, v)))
            }
        }
    }
}

func renderCanvas(scale: Int, pal: Palette, outPath: String) throws {
    let logicalW: CGFloat = 660.0
    let logicalH: CGFloat = 400.0
    let pxW = Int(logicalW) * scale
    let pxH = Int(logicalH) * scale
    let bytesPerRow = pxW * 4
    let buf = UnsafeMutablePointer<UInt8>.allocate(capacity: bytesPerRow * pxH)
    defer { buf.deallocate() }
    memset(buf, 0, bytesPerRow * pxH)

    guard let ctx = CGContext(
        data: buf, width: pxW, height: pxH,
        bitsPerComponent: 8, bytesPerRow: bytesPerRow,
        space: srgb, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else {
        fatalError("failed to create CGContext")
    }
    ctx.setAllowsAntialiasing(true)
    ctx.setShouldAntialias(true)
    ctx.setAllowsFontSmoothing(true)
    ctx.setShouldSmoothFonts(true)

    // Top-down logical coordinates (0,0 top-left -> 660,400 bottom-right) matching Finder Iloc.
    ctx.translateBy(x: 0, y: CGFloat(pxH))
    ctx.scaleBy(x: CGFloat(scale), y: -CGFloat(scale))

    // 1. Studio porcelain-platinum backdrop (DESIGN.md Light tokens -> guarantees >15:1 contrast for Finder labels)
    let bgGrad = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_bg_surface_elevated), cgColor(pal.light_bg_window), cgColor(pal.light_bg_sidebar)] as CFArray,
        locations: [0.0, 0.55, 1.0]
    )!
    ctx.drawLinearGradient(bgGrad, start: CGPoint(x: 330, y: 0), end: CGPoint(x: 330, y: 400), options: [])

    // 2. Soft overhead daylight studio key + whisper-delicate crimson warmth behind center bridge
    let topLight = CGGradient(
        colorsSpace: srgb,
        colors: [white(0.85), white(0.0)] as CFArray,
        locations: [0.0, 1.0]
    )!
    ctx.saveGState()
    ctx.scaleBy(x: 1.55, y: 0.72)
    ctx.drawRadialGradient(topLight, startCenter: CGPoint(x: 330 / 1.55, y: 8), startRadius: 0, endCenter: CGPoint(x: 330 / 1.55, y: 8), endRadius: 270, options: [])
    ctx.restoreGState()

    let redWash = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.085), cgColor(pal.light_accent_primary, alpha: 0.0)] as CFArray,
        locations: [0.0, 1.0]
    )!
    ctx.saveGState()
    ctx.scaleBy(x: 1.32, y: 0.85)
    ctx.drawRadialGradient(redWash, startCenter: CGPoint(x: 330 / 1.32, y: 196 / 0.85), startRadius: 0, endCenter: CGPoint(x: 330 / 1.32, y: 196 / 0.85), endRadius: 210, options: [])
    ctx.restoreGState()

    // 3. Precision architectural micro-dot grid (subtle cool graphite fading smoothly to edges)
    for gx in stride(from: 20.0, through: 640.0, by: 20.0) {
        for gy in stride(from: 20.0, through: 380.0, by: 20.0) {
            let dx = (gx - 330.0) / 310.0
            let dy = (gy - 196.0) / 180.0
            let fade = max(0.0, 1.0 - (dx * dx + dy * dy))
            if fade > 0.04 {
                ctx.setFillColor(cgColor(pal.light_text_muted, alpha: 0.14 * fade))
                ctx.fillEllipse(in: CGRect(x: gx - 0.65, y: gy - 0.65, width: 1.3, height: 1.3))
            }
        }
    }

    // 4. Precision top 2pt brand crimson highlight hairline fading cleanly into the edges
    let topRule = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.0), cgColor(pal.light_accent_primary, alpha: 0.88), cgColor(pal.light_accent_primary, alpha: 0.0)] as CFArray,
        locations: [0.0, 0.5, 1.0]
    )!
    ctx.saveGState()
    ctx.clip(to: CGRect(x: 0, y: 0, width: 660, height: 2.0))
    ctx.drawLinearGradient(topRule, start: CGPoint(x: 50, y: 0), end: CGPoint(x: 610, y: 0), options: [])
    ctx.restoreGState()

    // Quiet architectural corner registration ticks
    ctx.setStrokeColor(cgColor(pal.light_border_default, alpha: 0.82))
    ctx.setLineWidth(1.0)
    for (tx, ty, sx, sy) in [(18.0, 18.0, 1.0, 1.0), (642.0, 18.0, -1.0, 1.0), (18.0, 382.0, 1.0, -1.0), (642.0, 382.0, -1.0, -1.0)] {
        ctx.beginPath()
        ctx.move(to: CGPoint(x: tx + sx * 10, y: ty))
        ctx.addLine(to: CGPoint(x: tx, y: ty))
        ctx.addLine(to: CGPoint(x: tx, y: ty + sy * 10))
        ctx.strokePath()
    }

    // 5. Top centered brand lockup: [Obsidian Badge] BloodCrate
    let wordLine = makeTextLine("BloodCrate", size: 18.0, weight: 0.30, color: cgColor(pal.light_text_primary), kern: -0.35)
    let wordW = CGFloat(CTLineGetTypographicBounds(wordLine, nil, nil, nil))
    let badgeSize: CGFloat = 24.0
    let lockGap: CGFloat = 9.0
    let lockStartX = (logicalW - (badgeSize + lockGap + wordW)) * 0.5
    drawBrandBadge(ctx, cx: lockStartX + badgeSize * 0.5, cy: 48.0, size: badgeSize, pal: pal)
    drawTextTopDown(ctx, line: wordLine, x: lockStartX + badgeSize + lockGap, baselineY: 54.5)

    // 6. Sculpted ceramic-white optical drop-wells framing BloodCrate.app (180, 192) and Applications (480, 192)
    // Quiet pure-light interiors ensure >15:1 contrast behind macOS Finder's black live icon labels.
    let wellW: CGFloat = 192.0
    let wellH: CGFloat = 196.0
    let wellY: CGFloat = 108.0
    let leftRect = CGRect(x: 180.0 - wellW * 0.5, y: wellY, width: wellW, height: wellH)
    let rightRect = CGRect(x: 480.0 - wellW * 0.5, y: wellY, width: wellW, height: wellH)

    for (rect, isTarget) in [(leftRect, false), (rightRect, true)] {
        let p = roundedRectPath(rect, radius: 28.0)

        // Soft studio card elevation shadow
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: -4.0), blur: 18.0, color: black(isTarget ? 0.075 : 0.055))
        ctx.addPath(p)
        ctx.setFillColor(cgColor(pal.light_bg_surface))
        ctx.fillPath()
        ctx.restoreGState()

        // Subtle sculpted ceramic gradient interior (warm blush-tint on Applications drop target)
        ctx.saveGState()
        ctx.addPath(p)
        ctx.clip()
        let fillColors: [CGColor] = isTarget
            ? [cgColor(pal.light_bg_surface), cgColor("#FDF4F6")]
            : [cgColor(pal.light_bg_surface), cgColor(pal.light_bg_surface_elevated)]
        let fillGrad = CGGradient(colorsSpace: srgb, colors: fillColors as CFArray, locations: [0.0, 1.0])!
        ctx.drawLinearGradient(fillGrad, start: CGPoint(x: rect.midX, y: rect.minY), end: CGPoint(x: rect.midX, y: rect.maxY), options: [])
        ctx.restoreGState()

        // Crisp 1pt/1.25pt architectural border stroke
        ctx.saveGState()
        let strokePath = p.copy(strokingWithWidth: isTarget ? 1.25 : 1.0, lineCap: .round, lineJoin: .round, miterLimit: 4)
        ctx.addPath(strokePath)
        ctx.clip()
        let rimColors: [CGColor] = isTarget
            ? [cgColor(pal.light_accent_primary, alpha: 0.44), cgColor(pal.light_accent_primary, alpha: 0.22)]
            : [cgColor(pal.light_border_default, alpha: 0.90), cgColor(pal.light_border_subtle, alpha: 0.90)]
        let rimGrad = CGGradient(colorsSpace: srgb, colors: rimColors as CFArray, locations: [0.0, 1.0])!
        ctx.drawLinearGradient(rimGrad, start: CGPoint(x: rect.midX, y: rect.minY), end: CGPoint(x: rect.midX, y: rect.maxY), options: [])
        ctx.restoreGState()

        // Delicate inner etched drop-target dashed ring on Applications well
        if isTarget {
            let inner = rect.insetBy(dx: 7.0, dy: 7.0)
            ctx.saveGState()
            ctx.setStrokeColor(cgColor(pal.light_accent_primary, alpha: 0.24))
            ctx.setLineWidth(1.0)
            ctx.setLineDash(phase: 0, lengths: [4.5, 5.5])
            ctx.addPath(roundedRectPath(inner, radius: 22.0))
            ctx.strokePath()
            ctx.restoreGState()
        }
    }

    // 7. Sleek understated directional bridge centered at (330, 196)
    let bridgeY: CGFloat = 196.0
    let leftRail = CGGradient(colorsSpace: srgb, colors: [cgColor(pal.light_border_default, alpha: 0.0), cgColor(pal.light_accent_primary, alpha: 0.34)] as CFArray, locations: [0, 1])!
    let rightRail = CGGradient(colorsSpace: srgb, colors: [cgColor(pal.light_accent_primary, alpha: 0.42), cgColor(pal.light_accent_primary, alpha: 0.06)] as CFArray, locations: [0, 1])!
    for (x0, x1, g) in [(284.0, 304.0, leftRail), (356.0, 376.0, rightRail)] {
        ctx.saveGState()
        ctx.clip(to: CGRect(x: x0, y: bridgeY - 0.5, width: x1 - x0, height: 1.0))
        ctx.drawLinearGradient(g, start: CGPoint(x: x0, y: bridgeY), end: CGPoint(x: x1, y: bridgeY), options: [])
        ctx.restoreGState()
    }

    let medR: CGFloat = 21.0
    let medRect = CGRect(x: 330.0 - medR, y: bridgeY - medR, width: medR * 2, height: medR * 2)
    let medPath = CGPath(ellipseIn: medRect, transform: nil)
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -3.0), blur: 10.0, color: black(0.10))
    ctx.addPath(medPath)
    ctx.setFillColor(cgColor(pal.light_bg_surface))
    ctx.fillPath()
    ctx.restoreGState()

    ctx.saveGState()
    ctx.addPath(medPath.copy(strokingWithWidth: 1.15, lineCap: .round, lineJoin: .round, miterLimit: 4))
    ctx.clip()
    let medRim = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.52), cgColor(pal.light_border_default, alpha: 0.70)] as CFArray,
        locations: [0, 1]
    )!
    ctx.drawLinearGradient(medRim, start: CGPoint(x: 330, y: medRect.minY), end: CGPoint(x: 330, y: medRect.maxY), options: [])
    ctx.restoreGState()

    // Crisp crimson directional arrow inside pure ceramic medallion
    ctx.saveGState()
    ctx.setStrokeColor(cgColor(pal.light_accent_primary))
    ctx.setLineWidth(2.1)
    ctx.setLineCap(.round)
    ctx.setLineJoin(.round)
    ctx.beginPath()
    ctx.move(to: CGPoint(x: 322.5, y: bridgeY))
    ctx.addLine(to: CGPoint(x: 337.0, y: bridgeY))
    ctx.move(to: CGPoint(x: 331.5, y: bridgeY - 5.8))
    ctx.addLine(to: CGPoint(x: 337.5, y: bridgeY))
    ctx.addLine(to: CGPoint(x: 331.5, y: bridgeY + 5.8))
    ctx.strokePath()
    ctx.restoreGState()

    // 8. Quiet bottom instruction cue in crisp SF Pro Text
    let cueLine = makeTextLine("Drag BloodCrate to Applications", size: 12.5, weight: 0.12, color: cgColor(pal.light_text_secondary), kern: 0.0)
    let cueW = CGFloat(CTLineGetTypographicBounds(cueLine, nil, nil, nil))
    drawTextTopDown(ctx, line: cueLine, x: (logicalW - cueW) * 0.5, baselineY: 354.0)

    applyAntiBandingDither(data: buf, width: pxW, height: pxH)

    guard let image = ctx.makeImage(),
          let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, UTType.png.identifier as CFString, 1, nil) else {
        fatalError("failed to encode PNG")
    }
    let dpi = 72 * scale
    let props: [CFString: Any] = [
        kCGImagePropertyDPIWidth: dpi,
        kCGImagePropertyDPIHeight: dpi,
    ]
    CGImageDestinationAddImage(dest, image, props as CFDictionary)
    if !CGImageDestinationFinalize(dest) {
        fatalError("failed to write PNG to \(outPath)")
    }
}

let args = CommandLine.arguments
guard args.count == 4 else {
    fputs("Usage: render-dmg-bg.swift <palette.json> <out_1x.png> <out_2x.png>\n", stderr)
    exit(2)
}
let palData = try Data(contentsOf: URL(fileURLWithPath: args[1]))
let palette = try JSONDecoder().decode(Palette.self, from: palData)
try renderCanvas(scale: 1, pal: palette, outPath: args[2])
try renderCanvas(scale: 2, pal: palette, outPath: args[3])
