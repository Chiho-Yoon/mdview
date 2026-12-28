import AppKit

guard CommandLine.arguments.count == 4,
      let artwork = NSImage(contentsOfFile: CommandLine.arguments[1]), artwork.isValid,
      let original = artwork.representations.first, original.pixelsWide == original.pixelsHigh,
      original.pixelsWide >= 1024, original.hasAlpha else {
    fatalError("Expected a high-resolution square PNG with alpha, an iconset and a Dock PNG path.")
}
let iconset = URL(fileURLWithPath: CommandLine.arguments[2])

func writeIcon(_ pixels: Int, to file: URL, draw: (NSRect) -> Void) throws {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
    NSGraphicsContext.current?.imageInterpolation = .high
    draw(NSRect(x: 0, y: 0, width: pixels, height: pixels))
    NSGraphicsContext.current = nil
    try bitmap.representation(using: .png, properties: [:])!.write(to: file)
}

// Finder applies its own mask. Fill the entire square once at every resolution.
for points in [16, 32, 128, 256, 512] {
    for scale in 1...2 {
        let suffix = scale == 2 ? "@2x" : ""
        let file = iconset.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
        try writeIcon(points * scale, to: file) { canvas in
            NSColor(srgbRed: 0.85, green: 0.74, blue: 1, alpha: 1).setFill()
            canvas.fill(using: .copy)
            artwork.draw(in: canvas, from: .zero, operation: .sourceOver, fraction: 1)
        }
    }
}

// The visible purple body measures 1231 × 1175 in the original artwork. Keep
// that body square while letting the hair and antenna extend above it.
try writeIcon(1024, to: URL(fileURLWithPath: CommandLine.arguments[3])) { canvas in
    let width = 850.0
    let frame = NSRect(x: (canvas.width - width) / 2, y: 90,
                       width: width, height: width * 1231.0 / 1175.0)
    artwork.draw(in: frame, from: .zero, operation: .copy, fraction: 1)
}
