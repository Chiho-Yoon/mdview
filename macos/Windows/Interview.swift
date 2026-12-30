import SwiftUI
import AppKit
import WebKit

/// One embedded chat per interview window, using the workspace's authenticated server.
@MainActor
final class InterviewSession: NSObject, ObservableObject, WKNavigationDelegate, WKScriptMessageHandler {
    @Published private(set) var view:WKWebView?
    @Published private(set) var canReview = false
    @Published private(set) var problem = ""
    private(set) var server:WorkspaceServer?
    private(set) var sid = ""

    func disconnect() {
        view?.configuration.userContentController.removeScriptMessageHandler(forName:"proposalReady")
        view?.stopLoading()
        view = nil
        server = nil
        sid = ""
        problem = ""
        canReview = false
    }

    func connect(_ app:Viewer, space:Workspace, provider:String, restart:Bool) async {
        disconnect()
        do {
            let result = try await Backend.call("interviewSession",["id":space.id,"provider":provider,"restart":restart])
            try Task.checkCancellation()
            guard let id = result["sid"] as? String, UUID(uuidString:id) != nil else {
                throw Failure("Could not load this chat.")
            }
            let server = try app.workspaceServer(space)
            let config = WKWebViewConfiguration()
            config.websiteDataStore = server.store
            config.userContentController.add(self,name:"proposalReady")
            let web = ViewerWebView(frame:.zero,configuration:config)
            web.navigationDelegate = self
            web.uiDelegate = app
            self.server = server
            sid = id
            view = web
            server.load(web,chat:"/__mdview/chat?sid=\(id)&setup=plan&interview=1",embedded:true)
        } catch {
            if !Task.isCancelled { problem = L(error.localizedDescription) }
        }
    }

    func webView(_ webView:WKWebView, decidePolicyFor action:WKNavigationAction,
                 decisionHandler:@escaping @MainActor (WKNavigationActionPolicy)->Void) {
        guard webView === view, let origin = server?.origin,
              let url = action.request.url, action.targetFrame?.isMainFrame == true,
              url.scheme == origin.scheme, url.host == origin.host, url.port == origin.port,
              url.path == "/__mdview/chat",
              let query = URLComponents(url:url,resolvingAgainstBaseURL:false)?.queryItems,
              query.first(where:{ $0.name == "sid" })?.value == sid,
              query.first(where:{ $0.name == "interview" })?.value == "1"
        else { return decisionHandler(.cancel) }
        decisionHandler(.allow)
    }

    func userContentController(_ controller:WKUserContentController, didReceive message:WKScriptMessage) {
        guard message.webView === view, message.frameInfo.isMainFrame else { return }
        canReview = message.body as? Bool == true
    }

    func webView(_ webView:WKWebView, didFailProvisionalNavigation navigation:WKNavigation!, withError error:Error) {
        if webView === view, (error as NSError).code != NSURLErrorCancelled { problem = error.localizedDescription }
    }
    func webViewWebContentProcessDidTerminate(_ webView:WKWebView) {
        if webView === view { problem = L("Could not load this chat.") }
    }
}

private struct InterviewChat: NSViewRepresentable {
    let web:WKWebView
    func makeNSView(context:Context) -> WKWebView { web }
    func updateNSView(_ nsView:WKWebView,context:Context) {}
    func sizeThatFits(_ proposal:ProposedViewSize,nsView:WKWebView,context:Context) -> CGSize? {
        proposal.replacingUnspecifiedDimensions(by:CGSize(width:560,height:320))
    }
}

struct Interview: View {
    @ObservedObject var model:Model
    let space:Workspace
    @ObservedObject var session:InterviewSession
    @State private var provider:String
    @State private var attempt = 0
    @State private var restart = false

    init(model:Model, space:Workspace, session:InterviewSession = InterviewSession()) {
        self.model = model
        self.space = space
        self.session = session
        _provider = State(initialValue:model.providerEnabled("claude") && !model.providerEnabled("codex") ? "claude" : "codex")
    }

    private var trusted:Bool { model.latest(space).trusted }
    private var connected:Bool { model.providerEnabled(provider) }
    private var selection:Binding<String> {
        Binding(get:{provider},set:{ next in
            guard next != provider else { return }
            model.run {
                if let app = model.app, let panel = app.panels["interview"+space.id],
                   !(await app.canDiscard([panel])) { return }
                restart = false
                provider = next
            }
        })
    }

    var body:some View {
        VStack(spacing:0) {
            VStack(alignment:.leading,spacing:9) {
                HStack {
                    Label(L("Design your template in Plan mode"),systemImage:"wand.and.stars")
                        .font(.title2.bold())
                    Spacer()
                    Label(space.title,systemImage:"folder").lineLimit(1).truncationMode(.middle)
                        .foregroundStyle(.secondary).help(space.root)
                }
                HStack(spacing:12) {
                    Picker(L("Assistant"),selection:selection) {
                        Text("Claude Code").tag("claude")
                        Text("OpenAI Codex").tag("codex")
                    }.pickerStyle(.segmented).labelsHidden().frame(width:248)
                    Spacer()
                    if session.view != nil {
                        Button(L("New Interview")) {
                            guard model.confirm("Start a new interview?",
                                "Start over with this assistant. Design chats are temporary and stay out of Chat List.",
                                "New Interview") else { return }
                            restart = true
                            attempt += 1
                        }.buttonStyle(.link)
                    }
                }
            }.padding(.horizontal,22).padding(.vertical,16)
            Divider()
            Group {
                if !connected {
                    VStack(alignment:.leading,spacing:14) {
                        Text(L("Connect an assistant to start the interview.")).font(.headline)
                        AccountCard(model:model,tool:provider)
                        Text(L("You can return from File → Research Setup → Template Interview.")).foregroundStyle(.secondary)
                    }.padding(24)
                } else if !trusted {
                    VStack(spacing:14) {
                        Text(L("Trust this folder to start the interview.")).font(.headline)
                        Text(space.root).textSelection(.enabled)
                        Button(L("Trust Folder")) { model.run { _ = try await model.setTrust(space,enabled:true) } }
                    }.padding(22)
                } else if !session.problem.isEmpty {
                    VStack(spacing:12) {
                        Text(session.problem).textSelection(.enabled)
                        Button(L("Try Again")) { attempt += 1 }
                    }
                } else if let web = session.view {
                    InterviewChat(web:web).id(ObjectIdentifier(web))
                } else { ProgressView() }
            }.frame(maxWidth:.infinity,maxHeight:.infinity)
            Divider()
            HStack(spacing:16) {
                Button(L("Design Later")) { model.app?.finishInterview(space) }
                Spacer()
                Text(session.canReview ? L("Your proposal is ready to preview.") : L("Review the proposed files before creating them."))
                    .font(.callout).foregroundStyle(.secondary)
                Button(L("Review Structure")) { model.app?.reviewSuggestion(space,interview:session) }
                    .buttonStyle(.borderedProminent).disabled(!session.canReview)
            }.padding(.horizontal,20).padding(.vertical,14)
        }.background(Color(nsColor:.windowBackgroundColor))
        .onAppear { model.checkAccounts(["claude","codex"]) }
        .task(id:"\(provider)-\(trusted)-\(connected)-\(attempt)") {
            guard let app = model.app, trusted, connected else { session.disconnect(); return }
            let reset = restart
            restart = false
            await session.connect(app,space:model.latest(space),provider:provider,restart:reset)
        }
    }
}
