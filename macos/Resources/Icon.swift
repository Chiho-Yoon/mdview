// Build the Finder representations from the same transparent master used in the app.
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

guard CommandLine.arguments.count == 3 else { fatalError("Expected a PNG and an iconset directory.") }
let input = URL(fileURLWithPath: CommandLine.arguments[1])
let output = URL(fileURLWithPath: CommandLine.arguments[2])
guard let source = CGImageSourceCreateWithURL(input as CFURL, nil),
      let image = CGImageSourceCreateImageAtIndex(source, 0, nil),
      image.width == image.height, image.width >= 1024,
      [.first, .last, .premultipliedFirst, .premultipliedLast].contains(image.alphaInfo) else {
    fatalError("MDView needs square, high-resolution artwork with transparency.")
}

func render(pixels: Int) -> CGImage {
    let context = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8, bytesPerRow: 0,
                            space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let bounds = CGRect(x: 0, y: 0, width: pixels, height: pixels)
    context.clear(bounds)
    context.interpolationQuality = .high
    // Finder adds its own backing at small list sizes. A second inset makes the
    // faces and lettering too small. The full source already has transparent corners.
    if pixels <= 32 {
        context.draw(image, in: bounds)
    } else {
        // Reserve space inside the system mask for the curl, antenna and bottom
        // of the page. Draw the backing first and never clip the artwork to it.
        let unit = CGFloat(pixels) / 1024
        let base = bounds.insetBy(dx: 100 * unit, dy: 100 * unit)
        context.setFillColor(red: 0.954, green: 0.936, blue: 0.99, alpha: 1)
        context.addPath(CGPath(roundedRect: base, cornerWidth: 185 * unit, cornerHeight: 185 * unit, transform: nil))
        context.fillPath()
        context.draw(image, in: bounds.insetBy(dx: 144 * unit, dy: 144 * unit))
    }
    return context.makeImage()!
}

for points in [16, 32, 128, 256, 512] {
    for scale in 1...2 {
        let suffix = scale == 2 ? "@2x" : ""
        let file = output.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
        guard let dest = CGImageDestinationCreateWithURL(file as CFURL, UTType.png.identifier as CFString, 1, nil)
        else { fatalError("Cannot create \(file.lastPathComponent).") }
        CGImageDestinationAddImage(dest, render(pixels: points * scale), nil)
        guard CGImageDestinationFinalize(dest) else { fatalError("Cannot finish \(file.lastPathComponent).") }
    }
}
