import AppKit
import WebKit

struct ChatAlert: Decodable {
    let title, body, chat: String
}

@MainActor
final class WorkspaceServer {
    let space: Workspace
    let store = WKWebsiteDataStore.nonPersistent()
    private var process: Process?
    private let input = Pipe()
    private(set) var origin: URL?
    private var pending = [(WKWebView, String, String?, Bool)]()
    private var stopping = false
    private weak var app: Viewer?

    init(space: Workspace, app: Viewer) {
        self.space = space
        self.app = app
    }

    func start() throws {
        let task = Backend.process("server/viewer.py", [space.id])
        let output = Pipe()
        task.standardInput = input
        task.standardOutput = output
        try task.run()
        process = task
        let reader = output.fileHandleForReading
        // Each workspace holds its pipe open for notifications. Read only on
        // readiness so idle workspaces never occupy a shared blocking reader.
        let packets = AsyncStream<Data> { stream in
            stream.onTermination = { _ in reader.readabilityHandler = nil }
            reader.readabilityHandler = { handle in
                let data = handle.availableData
                if data.isEmpty { stream.finish() } else { stream.yield(data) }
            }
        }
        Task {
            defer { reader.readabilityHandler = nil }
            var buffer = Data()
            do {
                for await packet in packets {
                    if stopping { return }
                    buffer.append(packet)
                    while let newline = buffer.firstIndex(of:10) {
                        let line = Data(buffer[..<newline])
                        buffer.removeSubrange(...newline)
                        if line.isEmpty { continue }
                        if origin == nil {
                            try await ready(line)
                        } else if let alert = try? JSONDecoder().decode(ChatAlert.self, from:line) {
                            await app?.present(alert, space:space)
                        }
                        if stopping { return }
                    }
                    guard buffer.count <= 1_048_576 else { throw Failure("Invalid response from mdview.") }
                }
                if !stopping { app?.serverFailed(self, "The document server stopped. Reopen the workspace.") }
            } catch {
                if !stopping { app?.serverFailed(self, error.localizedDescription) }
            }
        }
        Task {
            try? await Task.sleep(for: .seconds(25))
            if !stopping && origin == nil { app?.serverFailed(self, "The workspace took too long to open.") }
        }
    }

    private func ready(_ data: Data) async throws {
        struct Handshake: Decodable { let port: Int; let key: String }
        let hello = try JSONDecoder().decode(Handshake.self, from: data)
        guard (1...65535).contains(hello.port), hello.key.count == 64,
              let url = URL(string:"http://127.0.0.1:\(hello.port)/"),
              let cookie = HTTPCookie(properties:[.domain:"127.0.0.1", .path:"/", .name:"mdview_key", .value:hello.key,
                                                  .discard:"TRUE", .sameSitePolicy:"Strict", HTTPCookiePropertyKey("HttpOnly"):"TRUE"])
        else { throw Failure("Invalid server handshake.") }
        await store.httpCookieStore.setCookie(cookie)
        origin = url
        for (view,doc,chat,embedded) in pending { load(view,doc:doc,chat:chat,embedded:embedded) }
        pending.removeAll()
    }

    func load(_ view: WKWebView, doc: String = "/", chat: String? = nil, embedded:Bool = false) {
        guard let origin else { pending.append((view, doc, chat, embedded)); return }
        if embedded {
            guard let chat, let url = URL(string:chat,relativeTo:origin)?.absoluteURL,
                  url.scheme == origin.scheme, url.host == origin.host, url.port == origin.port,
                  url.path == "/__mdview/chat" else { return }
            view.load(URLRequest(url:url))
            return
        }
        var components = URLComponents(url: origin.appendingPathComponent("__mdview/split"), resolvingAgainstBaseURL: false)!
        var query = [URLQueryItem(name:"doc",value:doc)]
        if let chat { query.append(URLQueryItem(name:"chat",value:chat)) }
        else if UserDefaults.standard.bool(forKey:"hideChat") { query.append(URLQueryItem(name:"closed",value:"1")) }
        components.queryItems = query
        view.load(URLRequest(url: components.url!))
    }

    func stop() {
        stopping = true
        pending.removeAll()
        try? input.fileHandleForWriting.close()
        // Closing the write end lets the server and its short-lived RPCs drain.
        // The viewer also observes EOF if the app exits unexpectedly.
        if let process, process.isRunning {
            Task {
                try? await Task.sleep(for:.seconds(3))
                if process.isRunning { process.terminate() }
            }
        }
    }
}
