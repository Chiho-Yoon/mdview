import AppKit
import SwiftUI

// Draw the original silhouette in the app. Finder can apply a separate mask to
// applicationIconImage, which would put a second frame around the artwork here.
@MainActor
struct AppLogo: View {
    static let artwork = NSImage(contentsOf: Backend.resources.appendingPathComponent("MDView.png"))
    let size: CGFloat

    var body: some View {
        Image(nsImage: Self.artwork ?? NSApp.applicationIconImage)
            .resizable().interpolation(.high).scaledToFit()
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }

    static func installDockIcon() {
        guard artwork != nil else { return }
        let tile = NSApp.dockTile
        let view = DockLogo(frame: NSRect(origin: .zero, size: tile.size))
        view.autoresizingMask = [.width, .height]
        tile.contentView = view
        tile.display()
    }
}

final class DockLogo: NSView {
    override func draw(_ dirtyRect: NSRect) {
        guard let artwork = AppLogo.artwork else { return }
        NSColor.clear.setFill()
        bounds.fill(using: .copy)
        let side = min(bounds.width, bounds.height)
        // Align the bottom of the page with nearby icons. Leave a little extra
        // room above the purple background for the hair and the antenna.
        let image = NSRect(x: bounds.midX - 0.41 * side, y: bounds.midY - 0.40 * side,
                           width: 0.82 * side, height: 0.82 * side)
        NSGraphicsContext.current?.imageInterpolation = .high
        artwork.draw(in: image, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
    }
}
