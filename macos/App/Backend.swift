import AppKit
import SwiftUI
import WebKit

typealias JSON = [String: Any]

struct Failure: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

struct Workspace: Identifiable, Equatable {
    let id: String
    let root: String
    var trusted: Bool
    let hidden: Bool
    var title: String { URL(fileURLWithPath: root).lastPathComponent }
    init?(_ object: JSON) {
        guard let id = object["id"] as? String, let root = object["root"] as? String else { return nil }
        self.id = id
        self.root = root
        trusted = object["trusted"] as? Bool == true
        hidden = object["hidden"] as? Bool == true
    }
}

enum Backend {
    static let resources = Bundle.main.resourceURL!
    static let python = Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/runtime/bin/python3.12")
    static let smoke = CommandLine.arguments.contains("--smoke-test")
    static let support: URL = {
        if smoke { return FileManager.default.temporaryDirectory.appendingPathComponent("mdviewTest-" + UUID().uuidString) }
        // Keep the original directory spelling on case-sensitive volumes.
        return FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("MDView")
    }()

    static func process(_ script: String, _ arguments: [String] = []) -> Process {
        let process = Process()
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        // Finder and Terminal launches use the same explicit search path and app state.
        var env = ["HOME": home, "PATH": "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                   "MDVIEW_SUPPORT": support.path, "LANG": "en_US.UTF-8"]
        for key in ["USER", "LOGNAME", "SSH_AUTH_SOCK", "TMPDIR", "SHELL", "TERM", "XPC_SERVICE_NAME"] {
            env[key] = ProcessInfo.processInfo.environment[key]
        }
        if smoke {
            env["HOME"] = support.path
            env["PATH"] = "/usr/bin:/bin"
        }
        process.environment = env
        process.currentDirectoryURL = resources
        process.executableURL = python
        process.arguments = ["-I", "-B", resources.appendingPathComponent("backend/" + script).path] + arguments
        return process
    }

    @MainActor static func call(_ op: String, _ fields: JSON = [:]) async throws -> JSON {
        var object = fields
        object["op"] = op
        let input = try JSONSerialization.data(withJSONObject: object)
        let response = try await Task.detached(priority: .userInitiated) {
            let process = process("command.py")
            let request = Pipe(), reply = Pipe()
            process.standardInput = request
            process.standardOutput = reply
            try process.run()
            try request.fileHandleForWriting.write(contentsOf: input)
            try request.fileHandleForWriting.close()
            let result = try reply.fileHandleForReading.readToEnd() ?? Data()
            process.waitUntilExit()
            guard process.terminationStatus == 0 else { throw Failure("The local service exited. Check the installation.") }
            return result
        }.value
        guard let envelope = try JSONSerialization.jsonObject(with: response) as? JSON else {
            throw Failure("Invalid response from mdview.")
        }
        if let message = envelope["error"] as? String { throw Failure(message) }
        return envelope["result"] as? JSON ?? [:]
    }

    static func formatted(_ object: Any?) -> String {
        guard let object, JSONSerialization.isValidJSONObject(object),
              let data = try? JSONSerialization.data(withJSONObject: object, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]) else { return "" }
        return String(decoding: data, as: UTF8.self)
    }
}

@MainActor
final class Model: ObservableObject {
    static let shared = Model()
    weak var app: Viewer?
    @Published var recent = [Workspace]()
    var visible: [Workspace] { recent.filter { !$0.hidden } }
    @Published var tools = [String: JSON]()
    @Published var defaults = [String: String]()
    @Published var structure = ""
    @Published var builtin = ""
    @Published var statuses = [String: String]()
    @Published var language = ""
    @Published var setupComplete = false
    @Published var accounts = [String:String]()
    @Published var tasks = Set<String>()
    @Published var loginWatch = [String:Task<Void,Never>]()
    private var refreshNumber = 0

    func refresh() async throws {
        refreshNumber += 1
        let number = refreshNumber
        let result = try await Backend.call("info")
        guard number == refreshNumber else { return }
        let code = result["language"] as? String ?? ""
        if language != code {
            Interface.language = code
            language = code
            app?.changeLanguage()
        }
        setupComplete = result["setupComplete"] as? Bool == true
        recent = (result["recent"] as? [JSON] ?? []).compactMap(Workspace.init)
        let programs = result["tools"] as? [JSON] ?? []
        tools = Dictionary(uniqueKeysWithValues: programs.compactMap { item in
            guard let name = item["name"] as? String else { return nil }
            return (name, item)
        })
        accounts = accounts.filter { providerEnabled($0.key) }
        defaults = result["settings"] as? [String: String] ?? [:]
        structure = Backend.formatted(result["structure"])
        builtin = Backend.formatted(result["builtin"])
    }

    func providerEnabled(_ name: String) -> Bool { tools[name]?["enabled"] as? Bool == true }
    func latest(_ space: Workspace) -> Workspace { recent.first { $0.id == space.id } ?? space }

    func run(_ operation: @escaping @MainActor () async throws -> Void) {
        Task {
            do { try await operation() }
            catch { report(error) }
        }
    }

    func report(_ error: Error) {
        if Backend.smoke {
            let details = (error as NSError).userInfo["WKJavaScriptExceptionMessage"] as? String ?? ""
            app?.fail(error.localizedDescription + " " + details)
            return
        }
        let dialog = NSAlert()
        dialog.messageText = "mdview"
        dialog.informativeText = L(error.localizedDescription)
        dialog.runModal()
    }

    func confirm(_ title: String, _ message: String, _ button: String) -> Bool {
        let alert = NSAlert()
        alert.messageText = L(title)
        alert.informativeText = L(message)
        alert.addButton(withTitle: L("Cancel"))
        alert.addButton(withTitle: L(button))
        return alert.runModal() == .alertSecondButtonReturn
    }

    func chooseFolder(_ prompt: String = "Open") -> String? {
        let chooser = NSOpenPanel()
        chooser.canChooseFiles = false
        chooser.canChooseDirectories = true
        chooser.canCreateDirectories = true
        chooser.prompt = L(prompt)
        return chooser.runModal() == .OK ? chooser.url?.path : nil
    }

    func open(path: String, reconnect: String? = nil) {
        run {
            var request: JSON = ["path":path]
            request["id"] = reconnect
            let response = try await Backend.call(reconnect == nil ? "open" : "reconnect", request)
            guard let item = Workspace(response) else { throw Failure("Cannot open the selected folder.") }
            try await self.refresh()
            self.app?.open(item)
        }
    }

    func hideRecent(_ space:Workspace) {
        run {
            _ = try await Backend.call("hideRecent",["id":space.id])
            try await self.refresh()
        }
    }

    func setTrust(_ item: Workspace, enabled: Bool,
                  startChat: (view:WKWebView, provider:String)? = nil) async throws -> Bool {
        if enabled && !confirm(L("Trust {0}?",item.title), L("AI assistants and Git can run commands using this folder’s instructions and configuration. Trust it only if you know its source.")+"\n\n"+item.root, "Trust Folder") { return false }
        if !enabled && !confirm("Stop trusting this workspace?", "New requests will be blocked. Already running commands may continue. End active processes in Chat first.", "Remove Trust") { return false }
        _ = try await Backend.call("trust", ["id":item.id,"enabled":enabled])
        try await refresh()
        app?.refreshConnections(in:item.id, startChat:startChat)
        return true
    }

    func assist(_ source: Workspace?, mode: String, provider: String, editDefault: Bool = false) {
        guard providerEnabled(provider) else { app?.showSettings(section: "AI Assistants"); return }
        run {
            let item: Workspace
            if let source {
                item = self.latest(source)
            } else {
                guard let path = self.chooseFolder("Choose a Folder for Setup Chat") else { return }
                guard let opened = Workspace(try await Backend.call("open", ["path":path])) else { return }
                item = opened
                try await self.refresh()
            }
            if !item.trusted {
                guard try await self.setTrust(item, enabled:true) else { return }
            }
            let response = try await Backend.call("designSession",["id":item.id,"mode":mode,"provider":provider,"editDefault":editDefault])
            guard let sid = response["sid"] as? String else { throw Failure("Could not load this chat.") }
            let route = "/__mdview/chat?sid=\(sid)&setup=\(mode)&design=1"
            self.app?.open(self.latest(item), chat: route, setup: true, editDefault:editDefault)
        }
    }
}
