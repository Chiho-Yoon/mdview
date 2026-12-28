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
        guard let icon = NSImage(contentsOf: Backend.resources.appendingPathComponent("RunningIcon.png")),
              icon.isValid else { return }
        NSApp.applicationIconImage = icon
        let tile = NSApp.dockTile
        let view = NSImageView(frame: NSRect(origin: .zero, size: tile.size))
        view.autoresizingMask = [.width, .height]
        view.imageScaling = .scaleProportionallyUpOrDown
        view.image = icon
        tile.contentView = view
        tile.display()
    }
}
