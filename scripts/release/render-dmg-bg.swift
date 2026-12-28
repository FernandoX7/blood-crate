#!/usr/bin/env swift
// SPDX-License-Identifier: MIT OR Apache-2.0
// Native CoreGraphics + CoreText pixel-perfect Retina DMG canvas renderer (660x400 @1x / 1320x800 @2x).
// Synced to DESIGN.md daylight porcelain-platinum + obsidian + crimson tokens for WCAG AAA Finder labels.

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
    let light_text_primary: String
    let light_text_secondary: String
    let dark_accent_hover: String
    let dark_accent_primary: String
    let dark_accent_pressed: String
}

let srgb = CGColorSpace(name: CGColorSpace.sRGB)!
let gradOpts: CGGradientDrawingOptions = [.drawsBeforeStartLocation, .drawsAfterEndLocation]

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
    ctx.translateBy(x: x.rounded(), y: baselineY.rounded())
    ctx.scaleBy(x: 1.0, y: -1.0)
    ctx.textPosition = .zero
    CTLineDraw(line, ctx)
    ctx.restoreGState()
}

func loadIconImage(_ path: String) -> CGImage {
    let url = URL(fileURLWithPath: path) as CFURL
    guard let src = CGImageSourceCreateWithURL(url, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        fatalError("failed to load icon PNG from \(path)")
    }
    return img
}

func drawImageTopDown(_ ctx: CGContext, img: CGImage, rect: CGRect) {
    ctx.saveGState()
    ctx.interpolationQuality = .high
    ctx.translateBy(x: rect.minX, y: rect.maxY)
    ctx.scaleBy(x: 1.0, y: -1.0)
    ctx.draw(img, in: CGRect(origin: .zero, size: rect.size))
    ctx.restoreGState()
}

func applyBackgroundDither(data: UnsafeMutablePointer<UInt8>, width: Int, height: Int) {
    // Subtle 4x4 ordered Bayer dither (+-1/255) applied strictly to the background gradient layer
    // BEFORE drawing sharp vector geometry, strokes, medallion, or typography.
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

func drawDropWell(_ ctx: CGContext, rect: CGRect, isTarget: Bool, scale: Int, pal: Palette) {
    let radius: CGFloat = 28.0
    let fillPath = roundedRectPath(rect, radius: radius)

    // 2-layer Apple elevation shadow: soft ambient spread + crisp tight contact shadow.
    // Note: CGContext.setShadow offset is in device pixels (y-up), so negative y casts downward.
    let sc = CGFloat(scale)
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -5.0 * sc), blur: 18.0 * sc, color: black(isTarget ? 0.075 : 0.055))
    ctx.addPath(fillPath)
    ctx.setFillColor(cgColor(pal.light_bg_surface))
    ctx.fillPath()
    ctx.restoreGState()

    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -1.0 * sc), blur: 3.0 * sc, color: black(0.055))
    ctx.addPath(fillPath)
    ctx.setFillColor(cgColor(pal.light_bg_surface))
    ctx.fillPath()
    ctx.restoreGState()

    // Pure ceramic interior fill (quiet high-contrast pocket under icons and black Finder labels).
    ctx.saveGState()
    ctx.addPath(fillPath)
    ctx.clip()
    let fillColors: [CGColor] = isTarget
        ? [cgColor(pal.light_bg_surface), cgColor("#FEF6F7")]
        : [cgColor(pal.light_bg_surface), cgColor("#FAFBFD")]
    let fillGrad = CGGradient(colorsSpace: srgb, colors: fillColors as CFArray, locations: [0.0, 1.0])!
    ctx.drawLinearGradient(fillGrad, start: CGPoint(x: rect.midX, y: rect.minY), end: CGPoint(x: rect.midX, y: rect.maxY), options: gradOpts)
    ctx.restoreGState()

    // Pixel-aligned 100% complete unbroken 360-degree outer border (zero clipped top/bottom!).
    let strokeW: CGFloat = isTarget ? 1.5 : 1.0
    let halfInset: CGFloat = (scale == 1) ? 0.5 : (strokeW * 0.5)
    let borderRect = rect.insetBy(dx: halfInset, dy: halfInset)
    let borderPath = roundedRectPath(borderRect, radius: radius - halfInset)
    ctx.saveGState()
    ctx.addPath(borderPath)
    ctx.setLineWidth(strokeW)
    ctx.setStrokeColor(isTarget ? cgColor(pal.light_accent_primary, alpha: 0.42) : cgColor("#CBD2DF", alpha: 0.95))
    ctx.strokePath()
    ctx.restoreGState()

    // Mathematically closed symmetric inner dashed drop guide on the Applications target well.
    if isTarget {
        let inset: CGFloat = 8.5
        let innerRect = rect.insetBy(dx: inset, dy: inset)
        let innerR = radius - inset
        let perim = 2.0 * (innerRect.width - 2.0 * innerR)
            + 2.0 * (innerRect.height - 2.0 * innerR)
            + 2.0 * CGFloat.pi * innerR
        let count: CGFloat = 68.0
        let period = perim / count
        let dash = period * 0.46
        let gap = period - dash

        ctx.saveGState()
        ctx.addPath(roundedRectPath(innerRect, radius: innerR))
        ctx.setLineWidth(1.0)
        ctx.setLineCap(.round)
        ctx.setLineDash(phase: dash * 0.5, lengths: [dash, gap])
        ctx.setStrokeColor(cgColor(pal.light_accent_primary, alpha: 0.30))
        ctx.strokePath()
        ctx.restoreGState()
    }
}

func drawDirectionalBridge(_ ctx: CGContext, cx: CGFloat, cy: CGFloat, scale: Int, pal: Palette) {
    let sc = CGFloat(scale)

    // Pixel-aligned flanking hairline rails (y snapped to 0.5pt at 1x for razor sharpness).
    let railY = (scale == 1) ? (cy.rounded() + 0.5) : cy.rounded()
    let leftRail = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.0), cgColor(pal.light_accent_primary, alpha: 0.36)] as CFArray,
        locations: [0.0, 1.0]
    )!
    let rightRail = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.36), cgColor(pal.light_accent_primary, alpha: 0.0)] as CFArray,
        locations: [0.0, 1.0]
    )!
    for (x0, x1, grad) in [(282.0, 303.0, leftRail), (357.0, 378.0, rightRail)] {
        ctx.saveGState()
        ctx.clip(to: CGRect(x: x0, y: railY - 0.5, width: x1 - x0, height: 1.0))
        ctx.drawLinearGradient(grad, start: CGPoint(x: x0, y: railY), end: CGPoint(x: x1, y: railY), options: gradOpts)
        ctx.restoreGState()
    }

    // Complete 360-degree crimson-ruby circular medallion (44x44pt) with zero gaps or flat clipping.
    let r: CGFloat = 22.0
    let medRect = CGRect(x: cx - r, y: cy - r, width: r * 2.0, height: r * 2.0)

    // Soft crimson-tinted ambient shadow + tight contact shadow.
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -4.0 * sc), blur: 12.0 * sc, color: cgColor(pal.light_accent_primary, alpha: 0.28))
    ctx.setFillColor(cgColor(pal.dark_accent_primary))
    ctx.fillEllipse(in: medRect)
    ctx.restoreGState()

    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -1.0 * sc), blur: 2.5 * sc, color: black(0.14))
    ctx.setFillColor(cgColor(pal.dark_accent_primary))
    ctx.fillEllipse(in: medRect)
    ctx.restoreGState()

    // Rich crimson vertical gradient inside exact smooth ellipse clip.
    ctx.saveGState()
    ctx.addEllipse(in: medRect)
    ctx.clip()
    let fillGrad = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.dark_accent_hover), cgColor(pal.dark_accent_primary), cgColor(pal.dark_accent_pressed)] as CFArray,
        locations: [0.0, 0.52, 1.0]
    )!
    ctx.drawLinearGradient(fillGrad, start: CGPoint(x: cx, y: medRect.minY), end: CGPoint(x: cx, y: medRect.maxY), options: gradOpts)
    ctx.restoreGState()

    // Crisp, unbroken inner hairline specular ring (native strokeEllipse, inset safely inside circle).
    ctx.saveGState()
    ctx.setLineWidth(1.0)
    ctx.setStrokeColor(white(0.28))
    ctx.strokeEllipse(in: medRect.insetBy(dx: 0.75, dy: 0.75))
    ctx.restoreGState()

    // Razor-sharp pure-white directional arrow optically centered inside the medallion.
    ctx.saveGState()
    ctx.setStrokeColor(white(0.98))
    ctx.setLineWidth(2.25)
    ctx.setLineCap(.round)
    ctx.setLineJoin(.round)
    ctx.beginPath()
    ctx.move(to: CGPoint(x: cx - 7.5, y: cy))
    ctx.addLine(to: CGPoint(x: cx + 7.0, y: cy))
    ctx.move(to: CGPoint(x: cx + 1.5, y: cy - 5.75))
    ctx.addLine(to: CGPoint(x: cx + 7.5, y: cy))
    ctx.addLine(to: CGPoint(x: cx + 1.5, y: cy + 5.75))
    ctx.strokePath()
    ctx.restoreGState()
}

func renderCanvas(scale: Int, pal: Palette, iconImg: CGImage, outPath: String) throws {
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

    // 1. Clean studio porcelain-platinum backdrop (DESIGN.md Light tokens).
    let bgGrad = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor("#FAFBFC"), cgColor(pal.light_bg_window), cgColor(pal.light_bg_sidebar)] as CFArray,
        locations: [0.0, 0.55, 1.0]
    )!
    ctx.drawLinearGradient(bgGrad, start: CGPoint(x: 330, y: 0), end: CGPoint(x: 330, y: 400), options: gradOpts)

    // Soft overhead studio softbox + subtle central crimson warmth.
    let topLight = CGGradient(colorsSpace: srgb, colors: [white(0.88), white(0.0)] as CFArray, locations: [0.0, 1.0])!
    ctx.saveGState()
    ctx.scaleBy(x: 1.55, y: 0.72)
    ctx.drawRadialGradient(topLight, startCenter: CGPoint(x: 330 / 1.55, y: 8), startRadius: 0, endCenter: CGPoint(x: 330 / 1.55, y: 8), endRadius: 270, options: [])
    ctx.restoreGState()

    let redWash = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.065), cgColor(pal.light_accent_primary, alpha: 0.0)] as CFArray,
        locations: [0.0, 1.0]
    )!
    ctx.saveGState()
    ctx.scaleBy(x: 1.32, y: 0.85)
    ctx.drawRadialGradient(redWash, startCenter: CGPoint(x: 330 / 1.32, y: 196 / 0.85), startRadius: 0, endCenter: CGPoint(x: 330 / 1.32, y: 196 / 0.85), endRadius: 210, options: [])
    ctx.restoreGState()

    // Apply anti-banding dither ONLY to the smooth background gradients BEFORE crisp foreground artwork!
    applyBackgroundDither(data: buf, width: pxW, height: pxH)

    // 2. Crisp 2pt top brand crimson hairline bar fading smoothly to edges.
    let topRule = CGGradient(
        colorsSpace: srgb,
        colors: [cgColor(pal.light_accent_primary, alpha: 0.0), cgColor(pal.light_accent_primary, alpha: 0.90), cgColor(pal.light_accent_primary, alpha: 0.0)] as CFArray,
        locations: [0.0, 0.5, 1.0]
    )!
    ctx.saveGState()
    ctx.clip(to: CGRect(x: 0, y: 0, width: 660, height: 2.0))
    ctx.drawLinearGradient(topRule, start: CGPoint(x: 44, y: 0), end: CGPoint(x: 616, y: 0), options: gradOpts)
    ctx.restoreGState()

    // Pixel-snapped architectural corner registration ticks (exact 0.5pt grid at 1x -> zero blur).
    let snapOff: CGFloat = (scale == 1) ? 0.5 : 0.0
    ctx.setStrokeColor(cgColor(pal.light_border_default, alpha: 0.95))
    ctx.setLineWidth(1.0)
    for (tx, ty, sx, sy) in [(18.0, 18.0, 1.0, 1.0), (642.0, 18.0, -1.0, 1.0), (18.0, 382.0, 1.0, -1.0), (642.0, 382.0, -1.0, -1.0)] {
        let px = tx + (sx > 0 ? snapOff : -snapOff)
        let py = ty + (sy > 0 ? snapOff : -snapOff)
        ctx.beginPath()
        ctx.move(to: CGPoint(x: px + sx * 10.0, y: py))
        ctx.addLine(to: CGPoint(x: px, y: py))
        ctx.addLine(to: CGPoint(x: px, y: py + sy * 10.0))
        ctx.strokePath()
    }

    // 3. Top centered brand lockup using the actual compiled Liquid Glass app icon + SF Pro Semibold.
    let wordLine = makeTextLine("BloodCrate", size: 19.0, weight: 0.30, color: cgColor(pal.light_text_primary), kern: -0.35)
    let wordW = CGFloat(CTLineGetTypographicBounds(wordLine, nil, nil, nil))
    let iconSize: CGFloat = 32.0
    let lockGap: CGFloat = 8.0
    let lockStartX = ((logicalW - (iconSize + lockGap + wordW)) * 0.5).rounded()
    drawImageTopDown(ctx, img: iconImg, rect: CGRect(x: lockStartX, y: 33.0, width: iconSize, height: iconSize))
    drawTextTopDown(ctx, line: wordLine, x: lockStartX + iconSize + lockGap, baselineY: 55.5)

    // 4. Two pixel-perfect ceramic optical drop-wells framing BloodCrate.app (180, 192) & Applications (480, 192).
    let wellW: CGFloat = 192.0
    let wellH: CGFloat = 196.0
    let wellY: CGFloat = 108.0
    drawDropWell(ctx, rect: CGRect(x: 180.0 - wellW * 0.5, y: wellY, width: wellW, height: wellH), isTarget: false, scale: scale, pal: pal)
    drawDropWell(ctx, rect: CGRect(x: 480.0 - wellW * 0.5, y: wellY, width: wellW, height: wellH), isTarget: true, scale: scale, pal: pal)

    // 5. Complete crimson-ruby circular directional medallion centered at (330, 196).
    drawDirectionalBridge(ctx, cx: 330.0, cy: 196.0, scale: scale, pal: pal)

    // 6. Quiet bottom instruction cue in crisp SF Pro Text.
    let cueLine = makeTextLine("Drag BloodCrate to Applications", size: 13.0, weight: 0.10, color: cgColor(pal.light_text_secondary), kern: 0.0)
    let cueW = CGFloat(CTLineGetTypographicBounds(cueLine, nil, nil, nil))
    drawTextTopDown(ctx, line: cueLine, x: (logicalW - cueW) * 0.5, baselineY: 354.0)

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
guard args.count == 5 else {
    fputs("Usage: render-dmg-bg.swift <palette.json> <icon_256.png> <out_1x.png> <out_2x.png>\n", stderr)
    exit(2)
}
let palData = try Data(contentsOf: URL(fileURLWithPath: args[1]))
let palette = try JSONDecoder().decode(Palette.self, from: palData)
let iconImg = loadIconImage(args[2])
try renderCanvas(scale: 1, pal: palette, iconImg: iconImg, outPath: args[3])
try renderCanvas(scale: 2, pal: palette, iconImg: iconImg, outPath: args[4])
