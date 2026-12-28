import AppKit
import WebKit
import UniformTypeIdentifiers

final class ViewerWebView: WKWebView {
    override func willOpenMenu(_ menu: NSMenu, with event: NSEvent) {
        super.willOpenMenu(menu, with: event)
        // WebKit inserts these even for an otherwise empty subframe. Keep editing and link actions.
        for item in menu.items {
            let id = item.identifier?.rawValue ?? ""
            if id.hasPrefix("WKMenuItemIdentifierOpen") && id.hasSuffix("InNewWindow") {
                menu.removeItem(item)
            }
        }
        if menu.items.allSatisfy(\.isSeparatorItem) { menu.removeAllItems() }
    }
}

@MainActor
final class ImageMenu: NSObject, WKScriptMessageHandler {
    // A private script world keeps the page (including HTML previews) out of the native bridge.
    // Capture the actual image in its own frame, including the selected <picture> variant.
    static func install(in config: WKWebViewConfiguration) {
        let controller = config.userContentController
        controller.add(ImageMenu(), contentWorld: .defaultClient, name: "imageMenu")
        controller.addUserScript(WKUserScript(source: """
            window.addEventListener("contextmenu", event => {
                if (!event.isTrusted) return;
                const image = event.target;
                if (!(image instanceof HTMLImageElement || image instanceof HTMLCanvasElement)) return;
                event.preventDefault();
                const canvasOnly = image instanceof HTMLCanvasElement;
                const src = canvasOnly ? "" : image.currentSrc || image.src;
                const url = src ? new URL(src, document.baseURI) : null;
                const vector = url?.pathname.toLowerCase().endsWith(".svg") || src.startsWith("data:image/svg+xml");

                function encode(blob) {
                    return new Promise((resolve, reject) => {
                        const reader = new FileReader();
                        reader.onload = () => resolve(reader.result.split(",")[1]);
                        reader.onerror = reject;
                        reader.readAsDataURL(blob);
                    });
                }

                async function original() {
                    if (url.protocol === "data:") {
                        const comma = src.indexOf(","), header = src.slice(5, comma);
                        const mime = header.split(";")[0].toLowerCase();
                        const body = src.slice(comma + 1);
                        const bytes = header.endsWith(";base64") ? body : await encode(new Blob([decodeURIComponent(body)]));
                        return {mime, bytes};
                    }
                    // Use the actual <picture> source, including the theme and raw-file query.
                    // Keep retrieval inside WebKit's origin and sandbox restrictions.
                    if (!["http:", "blob:"].includes(url.protocol) || url.origin !== location.origin) return {};
                    const response = await fetch(url, {mode:"same-origin", redirect:"error", cache:"force-cache"});
                    if (!response.ok) return {};
                    const blob = await response.blob();
                    const mime = blob.type.split(";")[0];
                    if (!mime.startsWith("image/")) return {};
                    const name = decodeURIComponent(url.pathname.split("/").pop());
                    return {mime, name, bytes:await encode(blob)};
                }

                function raster() {
                    if (canvasOnly) return image.toDataURL("image/png").split(",")[1];
                    let w = image.naturalWidth || image.width, h = image.naturalHeight || image.height;
                    if (!w || !h) return "";
                    if (vector) {
                        // Only for clipboard clients that cannot use the original SVG.
                        const scale = Math.min(4, 8192 / Math.max(w,h), Math.sqrt(16000000 / (w*h)));
                        w = Math.max(1, Math.floor(w * scale));
                        h = Math.max(1, Math.floor(h * scale));
                    }
                    const canvas = document.createElement("canvas");
                    canvas.width = w;
                    canvas.height = h;
                    try {
                        canvas.getContext("2d").drawImage(image, 0, 0, w, h);
                        return canvas.toDataURL("image/png").split(",")[1];
                    } finally {
                        canvas.width = 0;
                    }
                }

                window.mdviewExport = async save => {
                    if (canvasOnly) return {mime:"image/png", bytes:raster()};
                    const file = await original().catch(() => ({}));
                    if (!save && file.mime !== "image/png") {
                        try { file.png = raster(); } catch { /* Keep the original if drawing fails. */ }
                    }
                    return file;
                };
                window.webkit.messageHandlers.imageMenu.postMessage(null);
            }, true);
            """, injectionTime: .atDocumentStart, forMainFrameOnly: false, in: .defaultClient))
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.webView?.window != nil else { return }
        let menu = NSMenu()
        for (title, action) in [("Copy Image", #selector(copyImage)), ("Save Image As…", #selector(saveImage))] {
            let item = menu.addItem(withTitle: L(title), action: action, keyEquivalent: "")
            item.target = self
            item.representedObject = message
        }
        menu.popUp(positioning: nil, at: NSEvent.mouseLocation, in: nil)
    }

    @objc private func copyImage(_ item: NSMenuItem) { export(item, save: false) }
    @objc private func saveImage(_ item: NSMenuItem) { export(item, save: true) }

    private func export(_ item: NSMenuItem, save: Bool) {
        guard let message = item.representedObject as? WKScriptMessage,
              let view = message.webView, let window = view.window else { return }
        view.callAsyncJavaScript("return await window.mdviewExport(save)", arguments: ["save": save],
                                 in: message.frameInfo, in: .defaultClient) { result in
            guard case .success(let value) = result, let file = value as? [String: String] else {
                return Self.report("Cannot read the image.", in: window)
            }
            let type = file["mime"].flatMap { Self.types[$0] }
            let original = file["bytes"].flatMap { Data(base64Encoded: $0) }
            if save {
                guard let type, let suffix = type.preferredFilenameExtension, let original, !original.isEmpty else {
                    return Self.report("Cannot read the original image.", in: window)
                }
                let panel = NSSavePanel()
                panel.allowedContentTypes = [type]
                let name = file["name"] ?? ""
                let ext = (name as NSString).pathExtension
                panel.nameFieldStringValue = !name.contains("/") && !name.hasPrefix(".") &&
                    UTType(filenameExtension: ext) == type ? name : "Image.\(suffix)"
                panel.beginSheetModal(for: window) { response in
                    guard response == .OK, let file = panel.url else { return }
                    do { try original.write(to: file, options: .atomic) }
                    catch { Self.report(error.localizedDescription, in: window) }
                }
            } else {
                let png = type == .png ? original : file["png"].flatMap { Data(base64Encoded: $0) }
                if !Self.write(original, type: type, png: png, to: .general) {
                    Self.report("Cannot copy the image.", in: window)
                }
            }
        }
    }

    private static let types: [String: UTType] = [
        "image/png": .png, "image/jpeg": .jpeg, "image/svg+xml": .svg,
        "image/gif": .gif, "image/webp": .webP
    ]

    static func write(_ original: Data?, type: UTType?, png: Data?, to board: NSPasteboard) -> Bool {
        let item = NSPasteboardItem()
        if let original, let type, !original.isEmpty {
            item.setData(original, forType: NSPasteboard.PasteboardType(type.identifier))
        }
        if let png, let bitmap = NSBitmapImageRep(data: png) {
            if type != .png { item.setData(png, forType: .png) }
            if let tiff = bitmap.tiffRepresentation { item.setData(tiff, forType: .tiff) }
        }
        guard !item.types.isEmpty else { return false }
        board.clearContents()
        return board.writeObjects([item])
    }

    private static func report(_ message: String, in window: NSWindow) {
        let alert = NSAlert()
        alert.messageText = L(message)
        alert.beginSheetModal(for: window)
    }
}
