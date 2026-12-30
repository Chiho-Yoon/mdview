import AppKit
import Sparkle
import SwiftUI

@MainActor
final class Updates: NSObject, ObservableObject, SPUUpdaterDelegate {
    static let shared = Updates()
    let local = Bundle.main.object(forInfoDictionaryKey:"SUFeedURL") == nil
    private lazy var controller = SPUStandardUpdaterController(
        startingUpdater:false, updaterDelegate:self, userDriverDelegate:nil)
    private var started = false
    private var child: Process?
    private var input: Pipe?
    private var endpoint: String?
    @Published private(set) var preparing = false
    @Published private(set) var automatic = false
    @Published private(set) var lastChecked: Date?
    @Published private(set) var folder: URL?

    override init() {
        super.init()
        guard local, !Backend.smoke else { return }
        let adjacent = Bundle.main.bundleURL.deletingLastPathComponent()
        let selected = UserDefaults.standard.url(forKey:"previewUpdateFolder") ?? adjacent
        if containsFeed(selected) { folder = selected }
    }

    private func containsFeed(_ directory:URL) -> Bool {
        FileManager.default.isReadableFile(atPath:directory.appendingPathComponent("appcast.xml").path)
    }

    func start() throws {
        if started || Backend.smoke || (local && endpoint == nil) { return }
        let updater = controller.updater
        try updater.start()
        started = true
        automatic = updater.automaticallyChecksForUpdates
        lastChecked = updater.lastUpdateCheckDate
    }

    func setAutomatic(_ enabled:Bool) {
        guard started, !local else { return }
        controller.updater.automaticallyChecksForUpdates = enabled
        automatic = controller.updater.automaticallyChecksForUpdates
    }

    func check(choose:Bool = false) {
        guard !Backend.smoke, !preparing else { return }
        if started, controller.updater.sessionInProgress {
            // Bring the existing update dialog forward, preserving its download.
            controller.checkForUpdates(nil)
            return
        }
        preparing = true
        Model.shared.run {
            defer { self.preparing = false }
            do {
                if self.local {
                    guard let directory = try self.selectFolder(choose) else { return }
                    try await self.servePreview(directory)
                }
                try self.start()
                self.controller.checkForUpdates(nil)
            } catch {
                self.stopPreview()
                throw error
            }
        }
    }

    private func selectFolder(_ choose:Bool) throws -> URL? {
        if !choose, let folder, containsFeed(folder) { return folder }
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.directoryURL = folder
        panel.message = L("Select the update folder containing appcast.xml and the signed mdview disk image.")
        panel.prompt = L("Check for Updates")
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        guard containsFeed(url) else { throw Failure("This folder does not contain appcast.xml.") }
        folder = url
        UserDefaults.standard.set(url, forKey:"previewUpdateFolder")
        return url
    }

    // Sparkle resolves relative enclosures against an HTTP(S) feed. The preview
    // server is restricted to a random loopback URL for this check only.
    private func servePreview(_ directory:URL) async throws {
        stopPreview()
        let task = Backend.process("server/updates.py",[directory.path])
        let pipe = Pipe(), output = Pipe()
        task.standardInput = pipe
        task.standardOutput = output
        try task.run()
        child = task
        input = pipe
        let data = await Task.detached { output.fileHandleForReading.availableData }.value
        guard let value = String(data:data, encoding:.utf8)?.trimmingCharacters(in:.whitespacesAndNewlines),
              let url = URL(string:value), url.scheme == "http", url.host == "127.0.0.1",
              url.port != nil, url.lastPathComponent == "appcast.xml" else {
            throw Failure("Could not open the local update folder. Choose the folder again.")
        }
        endpoint = value
    }

    func stopPreview() {
        try? input?.fileHandleForWriting.close()
        input = nil
        child = nil
        endpoint = nil
    }

    func feedURLString(for updater:SPUUpdater) -> String? { endpoint }

    func updater(_ updater:SPUUpdater, didFinishUpdateCycleFor updateCheck:SPUUpdateCheck, error:Error?) {
        lastChecked = updater.lastUpdateCheckDate
        stopPreview()
    }
}

struct UpdateControls: View {
    @ObservedObject var updates = Updates.shared

    var body: some View {
        Section {
            HStack {
                Button(L("Check for Updates…")) { updates.check() }
                if updates.local {
                    Button(L("Choose Update Folder…")) { updates.check(choose:true) }
                }
                if updates.preparing { ProgressView().controlSize(.small) }
            }.disabled(updates.preparing)
            if updates.local {
                Text(L("This preview checks a local folder for signed updates. Select the folder containing appcast.xml and the DMG."))
                    .foregroundStyle(.secondary)
                if let folder = updates.folder {
                    Text(folder.path).font(.caption).lineLimit(1).truncationMode(.middle).help(folder.path)
                }
            } else {
                Toggle(L("Automatically check for updates"),
                       isOn:Binding(get:{ updates.automatic },set:updates.setAutomatic))
                Text(L("mdview checks GitHub Releases and asks before installing.")).foregroundStyle(.secondary)
            }
            if let date = updates.lastChecked {
                Text(L("Last checked · {0}", date.formatted())).font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}
