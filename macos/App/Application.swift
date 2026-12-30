import AppKit
import SwiftUI
import UserNotifications
import WebKit

extension ViewerWebView {
    @objc func findInPane(_ sender:Any?) {
        evaluateJavaScript("window.mdviewFind?.()")
    }
}

@MainActor
final class Viewer: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate, UNUserNotificationCenterDelegate {
    let model = Model.shared
    var windows = [NSWindow]()
    var panels = [String: NSWindow]()
    var interviewViews = [String: InterviewSession]()
    private var panelTitles = [String: @MainActor () -> String]()
    var servers = [String: WorkspaceServer]()
    var contexts = [NSWindow: WorkspaceServer]()
    var defaultEditors = Set<NSWindow>()
    weak var lastActive: NSWindow?
    var checkingClose = false
    var quitting = false
    let testing = Backend.smoke
    var smokeWindows: [WKWebView] = []
    var mostRecent: Workspace?
    static var chatCategory: UNNotificationCategory {
        UNNotificationCategory(identifier:"mdview.chat", actions:[
            UNNotificationAction(identifier:"mdview.current", title:L("Open in Current Window"), options:[.foreground]),
            UNNotificationAction(identifier:"mdview.new", title:L("Open in New Window"), options:[.foreground])
        ], intentIdentifiers:[], options:[])
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        model.app = self
        AppLogo.installDockIcon()
        UserDefaults.standard.register(defaults:["theme":"System","font":"System","fontSize":16,"sound":true,"alerts":true])
        makeMenu()
        if !testing {
            NSApp.activate(ignoringOtherApps:true)
            let center = UNUserNotificationCenter.current()
            center.delegate = self
            appearance()
        }
        model.run {
            try await self.model.refresh()
            self.changeLanguage()
            if !self.testing {
                do { try Updates.shared.start() } catch { self.model.report(error) }
            }
            if self.testing {
                try await self.smoke()
                NSApp.terminate(nil)
            } else if let step = SetupStep.startup(language:self.model.language,complete:self.model.setupComplete) {
                self.wizard(step)
            } else if UserDefaults.standard.bool(forKey:"reopenLast"), let last = self.model.visible.first,
                      FileManager.default.fileExists(atPath:last.root) {
                self.model.open(path:last.root)
            } else { self.welcome(nil) }
        }
    }

    var current: Workspace? {
        guard let window = NSApp.keyWindow.flatMap({ contexts[$0] != nil ? $0 : nil }) ?? lastActive ?? windows.last,
              let server = contexts[window] else { return nil }
        return model.latest(server.space)
    }

    func windowDidBecomeKey(_ notification: Notification) {
        if let w = notification.object as? NSWindow, contexts[w] != nil { lastActive = w }
    }

    func workspaceServer(_ space: Workspace) throws -> WorkspaceServer {
        if let previous = servers[space.id], previous.space.root != space.root {
            if contexts.values.contains(where: { $0 === previous }) || interviewViews.values.contains(where: { $0.server === previous }) {
                throw Failure("Close windows at the old location, then reopen this workspace.")
            }
            previous.stop()
            servers.removeValue(forKey: space.id)
        }
        if let existing = servers[space.id] { return existing }
        let server = WorkspaceServer(space:space,app:self)
        try server.start()
        servers[space.id] = server
        return server
    }

    func open(_ space: Workspace, doc: String = "/", chat: String? = nil, setup: Bool = false, editDefault: Bool = false) {
        do {
            let server = try workspaceServer(space)
            mostRecent = space
            let view = makeWindow(server, setup:setup)
            if editDefault, let window = view.window { defaultEditors.insert(window) }
            server.load(view,doc:doc,chat:chat)
            if testing { smokeWindows.append(view) }
            panels["welcome"]?.close()
            if !testing && (model.providerEnabled("codex") || model.providerEnabled("claude")) {
                requestNotifications()
            }
        } catch { model.report(error) }
    }

    func makeWindow(_ server: WorkspaceServer, setup: Bool = false) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = server.store
        config.preferences.javaScriptCanOpenWindowsAutomatically = true
        ImageMenu.install(in: config)
        let view = ViewerWebView(frame: .zero, configuration: config)
        view.uiDelegate = self
        view.navigationDelegate = self
        view.allowsBackForwardNavigationGestures = true
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width:1280,height:800)
        let rect = NSRect(x:0,y:0,width:min(1480,screen.width * 0.94),height:min(980,screen.height * 0.9))
        let window = NSWindow(contentRect:rect,styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.title = server.space.title + " — mdview"
        window.contentMinSize = NSSize(width:700,height:400)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentView = view
        let accessory = NSTitlebarAccessoryViewController()
        let bar = NSHostingView(rootView: WorkspaceBar(space:server.space, setup:setup, model:model))
        bar.frame = NSRect(x:0,y:0,width:setup ? 386 : 276,height:26)
        accessory.view = bar
        accessory.layoutAttribute = .right
        window.addTitlebarAccessoryViewController(accessory)
        window.center()
        if let previous = windows.last {
            window.cascadeTopLeft(from:NSPoint(x:previous.frame.minX+20,y:previous.frame.maxY-20))
        } else if !testing { window.setFrameAutosaveName("MainWorkspace") }
        windows.append(window)
        contexts[window] = server
        if !testing { window.makeKeyAndOrderFront(nil) }
        return view
    }

    func serverFailed(_ server: WorkspaceServer, _ message: String) {
        server.stop()
        if servers[server.space.id] === server { servers.removeValue(forKey:server.space.id) }
        if !quitting { fail(message) }
    }

    func refreshConnections(in workspaceID:String? = nil, startChat:(view:WKWebView, provider:String)? = nil) {
        if !testing && (model.providerEnabled("codex") || model.providerEnabled("claude")) {
            requestNotifications()
        }
        // Never reload a document editor or an active conversation when settings change.
        for window in windows {
            if let workspaceID, contexts[window]?.space.id != workspaceID { continue }
            guard let view = window.contentView as? WKWebView else { continue }
            let provider = startChat?.view === view ? startChat?.provider : nil
            view.callAsyncJavaScript("""
                window.mdviewRefreshUsage?.();
                const f = document.getElementById('chat-frame');
                const page = f?.contentDocument;
                if (!page) return;
                const input = page.getElementById('chat-input');
                if (page.location.pathname === '/__mdview/chats') {
                    // Continue only the original + action, in the window that requested trust.
                    if (provider && page.querySelector('.newchat[href="mdview://trust/' + provider + '"]')) {
                        const dir = new URLSearchParams(page.location.search).get('dir') || '';
                        page.location.replace('/__mdview/chat?' + new URLSearchParams({new:provider, dir}));
                    } else page.location.reload();
                } else if (input?.disabled && !input.value) page.location.reload();
                """,arguments:["provider":provider ?? ""],in:nil,in:.page,completionHandler:nil)
        }
    }

    func appearance() {
        let prefs = UserDefaults.standard
        let theme = prefs.string(forKey:"theme")
        NSApp.appearance = theme == "Dark" ? NSAppearance(named:.darkAqua) : theme == "Light" ? NSAppearance(named:.aqua) : nil
        let size = min(24,max(12,prefs.integer(forKey:"fontSize")))
        let font = ["System":"-apple-system","Serif":"Georgia","Monospaced":"Menlo"][prefs.string(forKey:"font") ?? ""] ?? "-apple-system"
        let code = """
        (() => {
            const apply = d => {
                if (!d?.body) return;
                d.body.style.fontSize='\(size)px';
                d.body.style.fontFamily='\(font)';
            };
            apply(document);
            for (const frame of document.querySelectorAll('#doc-frame,#chat-frame')) {
                if (frame.mdviewAppearance) frame.removeEventListener('load',frame.mdviewAppearance);
                frame.mdviewAppearance = () => apply(frame.contentDocument);
                frame.addEventListener('load',frame.mdviewAppearance);
                frame.mdviewAppearance();
            }
        })()
        """
        for window in windows {
            guard let view = window.contentView as? WKWebView else { continue }
            view.evaluateJavaScript(code)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !testing { appearance() }
    }

    func panel<V: View>(_ key: String, title: @autoclosure @escaping @MainActor () -> String,
                       width: CGFloat, height: CGFloat, replace: Bool = false,
                       @ViewBuilder content: () -> V) {
        if let old = panels[key] {
            if !replace { old.makeKeyAndOrderFront(nil); return }
            old.close()
        }
        let window = NSWindow(contentRect:NSRect(x:0,y:0,width:width,height:height),
                              styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title = title()
        panelTitles[key] = title
        window.isReleasedWhenClosed = false
        window.delegate = self
        setPanelContent(window,width:width,height:height,content:content())
        panels[key] = window
        if !testing { window.makeKeyAndOrderFront(nil) }
    }

    private func setPanelContent<V:View>(_ window:NSWindow, width:CGFloat, height:CGFloat, content:V) {
        let screen = (window.screen ?? NSScreen.main)?.visibleFrame.size ?? NSSize(width:1280,height:800)
        let size = NSSize(width:min(width,screen.width*0.95),height:min(height,screen.height*0.82))
        let host = NSHostingView(rootView:content.frame(maxWidth:.infinity,maxHeight:.infinity))
        // A ScrollView's ideal height can change when a long prompt arrives.
        // AppKit owns the window size. Only the content inside it should scroll.
        host.sizingOptions = []
        host.frame = NSRect(origin:.zero,size:size)
        host.autoresizingMask = [.width,.height]
        window.contentView = host
        window.contentMinSize = NSSize(width:min(size.width,640),height:min(size.height,420))
        window.setContentSize(size)
        window.center()
    }

    func changeLanguage() {
        makeMenu()
        if !testing { UNUserNotificationCenter.current().setNotificationCategories([Self.chatCategory]) }
        for (key, title) in panelTitles { panels[key]?.title = title() }
    }

    @objc func welcome(_ sender: Any?) {
        if model.language.isEmpty { wizard(.language); return }
        if panels["welcome"] != nil { model.checkAccounts(["claude","codex"]) }
        panel("welcome", title:"mdview",width:780,height:600) { Welcome(model:model) }
        panels["welcome"]?.contentMinSize = NSSize(width:680,height:560)
    }

    @objc func startWizard(_ sender:Any?) {
        wizard(model.language.isEmpty ? .language : .assistants)
    }

    func wizard(_ step:SetupStep) {
        panel("wizard",title:L("Workspace Setup"),width:720,height:600) {
            SetupWizard(model:model,draft:SetupDraft(step:step))
        }
    }

    func interview(_ space:Workspace, continuingWizard:Bool = false) {
        panels["welcome"]?.close()
        let key = "interview"+space.id
        let wizard = continuingWizard ? panels.removeValue(forKey:"wizard") : nil
        if let old = panels[key] {
            wizard?.close()
            if !testing { old.makeKeyAndOrderFront(nil) }
            return
        }
        let session = InterviewSession()
        interviewViews[space.id] = session
        let content = Interview(model:model,space:space,session:session)
        if let wizard {
            panelTitles.removeValue(forKey:"wizard")
            panelTitles[key] = { L("Template Interview") }
            wizard.title = L("Template Interview")
            panels[key] = wizard
            setPanelContent(wizard,width:740,height:620,content:content)
        } else {
            panel(key,title:L("Template Interview"),width:740,height:620) { content }
        }
    }
    func finishInterview(_ space:Workspace) {
        guard let panel = panels["interview"+space.id] else { return }
        model.run {
            guard await self.canDiscard([panel]) else { return }
            panel.close()
            if let old = self.windows.last(where:{ self.contexts[$0]?.space.id == space.id }) {
                if !self.testing { old.makeKeyAndOrderFront(nil) }
            } else {
                self.open(self.model.latest(space))
            }
        }
    }
    @objc func openFolder(_ sender: Any?) {
        if let folder = model.chooseFolder() { model.open(path:folder) }
    }
    @objc func newDocument(_ sender: Any?) {
        guard let current else { welcome(nil); return }
        createDocument(current,view:lastActive?.contentView as? WKWebView)
    }
    func createDocument(_ space: Workspace, view:WKWebView?) {
        model.run {
            let root = URL(fileURLWithPath:space.root,isDirectory:true)
            let panel = NSSavePanel()
            panel.nameFieldStringValue = "Untitled.md"
            panel.prompt = L("Create")
            panel.message = L("Choose a new file in {0}. Existing files are never replaced.",space.title)
            panel.canCreateDirectories = false
            panel.directoryURL = root
            if let path = try? await view?.evaluateJavaScript("document.getElementById('doc-frame')?.contentWindow.location.pathname") as? String,
               let decoded = path.removingPercentEncoding, !decoded.hasPrefix("/__mdview/") {
                let item = root.appendingPathComponent(String(decoded.drop(while:{$0=="/"})))
                panel.directoryURL = decoded.hasSuffix("/") ? item : item.deletingLastPathComponent()
            }
            guard panel.runModal() == .OK, let selection = panel.url else { return }
            let target = selection.pathExtension.isEmpty ? selection.appendingPathExtension("md") : selection
            let result = try await Backend.call("document",["id":space.id,"path":target.path])
            guard let url = result["url"] as? String else { throw Failure("Could not create the document.") }
            self.refreshFiles(space)
            self.open(self.model.latest(space),doc:url)
        }
    }
    @objc func newWorkspace(_ sender: Any?) { createWorkspace(clone:false) }
    @objc func cloneFolder(_ sender: Any?) { createWorkspace(clone:true) }
    func createWorkspace(clone: Bool) {
        panel("create",title:L(clone ? "Clone Repository" : "New Workspace"),width:640,height:clone ? 400 : 585,replace:true) {
            NewWorkspace(model:model,clone:clone)
        }
    }
    @objc func showAbout(_ sender: Any?) { showSettings(section:"About") }
    @objc func settings(_ sender: Any?) { showSettings(section:"General") }
    func showSettings(section: String) {
        model.run { try await self.model.refresh() }
        panel("settings", title:L("Settings"),width:840,height:590,replace:true) {
            SettingsView(model:model,selection:section)
        }
    }
    @objc func researchSetup(_ sender: Any?) { if let current { showResearch(current) } else { welcome(nil) } }
    @objc func sourceControl(_ sender: Any?) { if let current { showGit(current) } else { welcome(nil) } }
    func showResearch(_ space:Workspace) {
        model.run {
            let result = try await Backend.call("structure",["id":space.id])
            if let structure = result["structure"] as? JSON {
                self.showLayout(space,draft:Backend.formatted(structure),useDefault:false)
            } else {
                self.panel("research",title:L("Research Setup")+" — "+space.title,width:580,height:430,replace:true) {
                    ResearchSetup(model:self.model,space:space,candidate:result["candidate"] as? JSON)
                }
            }
        }
    }

    // Reuse an idle workspace window. Never navigate away from another chat or an editor.
    @discardableResult
    func researchReady(_ space:Workspace) async -> WKWebView? {
        refreshFiles(space)
        for window in windows.reversed() where contexts[window]?.space.id == space.id {
            guard let view = window.contentView as? WKWebView, let server = contexts[window],
                  (try? await view.evaluateJavaScript("""
                      (() => {
                        const chat = document.getElementById('chat-frame')?.contentWindow?.location.pathname;
                        const doc = document.getElementById('doc-frame')?.contentDocument;
                        return (chat === '/__mdview/chats' || chat === 'blank') &&
                            doc?.location.pathname === '/' && !doc.getElementById('editor');
                      })()
                      """) as? Bool) == true else { continue }
            server.load(view,chat:"/__mdview/chats?welcome=research")
            if !testing { window.makeKeyAndOrderFront(nil) }
            return view
        }
        open(model.latest(space),chat:"/__mdview/chats?welcome=research")
        return windows.last?.contentView as? WKWebView
    }

    func showGit(_ space: Workspace) {
        panel("git"+space.id,title:L("Source Control")+" — "+space.title,width:920,height:640) {
            SourceControl(model:model,space:space)
        }
    }
    func showLayout(_ space: Workspace?, draft: String, useDefault: Bool, design:DesignSource? = nil) {
        panel("layout",title:space.map {L("Research Setup")+" — "+$0.title} ?? L("Default Research Structure"),width:820,height:650,replace:true) {
            LayoutEditor(model:model,space:space,text:draft,saveAsDefault:useDefault,design:design)
        }
    }

    func reviewSuggestion(_ space: Workspace, interview:InterviewSession? = nil) {
        let view:WKWebView
        let defaultsOnly:Bool
        if let interview, let chat = interview.view {
            view = chat
            defaultsOnly = false
        } else {
            guard interview == nil, let window = lastActive, contexts[window]?.space.id == space.id,
                  let chat = window.contentView as? WKWebView else { return }
            view = chat
            defaultsOnly = defaultEditors.contains(window)
        }
        model.run {
            let result = try await view.evaluateJavaScript("""
               (() => {
                   const chat = document.getElementById('chat-frame')?.contentWindow || window;
                   return {source:chat.mdviewProposal?.() || '', sid:chat.mdviewDesignID || ''};
               })()
            """) as? JSON
            let source = result?["source"] as? String ?? ""
            let sid = result?["sid"] as? String ?? ""
            let design = sid.isEmpty ? nil : DesignSource(space:space,sid:sid,view:view)
            if let interview, interview.view !== view { return }
            guard let raw = source.data(using:.utf8), let object = try? JSONSerialization.jsonObject(with:raw) as? JSON else {
                throw Failure("Ask the assistant for a fenced JSON structure first, or paste it in Settings → Research.")
            }
            self.showLayout(defaultsOnly ? nil : space,draft:Backend.formatted(object),useDefault:defaultsOnly,
                            design:design)
        }
    }

    @objc func reviewCurrent(_ sender: Any?) {
        if let session = interviewSession(NSApp.keyWindow), let space = session.server?.space {
            reviewSuggestion(space,interview:session)
            return
        }
        if let current { reviewSuggestion(current) }
    }

    @objc func newViewer(_ sender: Any?) { if let current { open(current) } else { welcome(nil) } }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if windows.isEmpty && panels.isEmpty {
            if let step = SetupStep.startup(language:model.language,complete:model.setupComplete) { wizard(step) }
            else if let mostRecent, servers[mostRecent.id] != nil { open(model.latest(mostRecent)) }
            else { welcome(nil) }
        }
        return true
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url, let window = webView.window, let server = contexts[window] else {
            return decisionHandler(.cancel)
        }
        if url.absoluteString == "about:blank" { return decisionHandler(.allow) }
        if url.scheme == "http", url.host == "127.0.0.1", url.port == server.origin?.port {
            if action.targetFrame == nil {
                makeWindow(server).load(action.request)
                return decisionHandler(.cancel)
            }
            return decisionHandler(.allow)
        }
        decisionHandler(.cancel)
        guard action.navigationType == .linkActivated else { return }
        if ["https","http","mailto"].contains(url.scheme ?? "") {
            NSWorkspace.shared.open(url)
            return
        }
        let origin = action.sourceFrame.securityOrigin
        guard action.targetFrame?.isMainFrame == true, origin.protocol == "http",
              origin.host == "127.0.0.1", origin.port == server.origin?.port else { return }
        switch url.absoluteString {
        case "mdview://assistants": showSettings(section:"AI Assistants")
        case "mdview://research": showResearch(model.latest(server.space))
        case "mdview://document": createDocument(server.space,view:webView)
        case "mdview://trust", "mdview://trust/codex", "mdview://trust/claude":
            let chat = url.path.isEmpty ? nil : (view:webView, provider:url.lastPathComponent)
            model.run {
                _ = try await self.model.setTrust(server.space,enabled:true,startChat:chat)
            }
        default: break
        }
    }

    private func interviewSession(_ window:NSWindow?) -> InterviewSession? {
        guard let window else { return nil }
        return interviewViews.first(where:{ panels["interview"+$0.key] === window })?.value
    }

    func windowWillClose(_ notification: Notification) {
        guard let window = notification.object as? NSWindow else { return }
        if let session = interviewSession(window) {
            session.disconnect()
            interviewViews = interviewViews.filter { $0.value !== session }
        }
        panels = panels.filter { $0.value !== window }
        panelTitles = panelTitles.filter { panels[$0.key] != nil }
        contexts.removeValue(forKey:window)
        defaultEditors.remove(window)
        windows.removeAll { $0 === window }
        if lastActive === window { lastActive = windows.last }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationWillTerminate(_ notification: Notification) {
        quitting = true
        Updates.shared.stopPreview()
        servers.values.forEach { $0.stop() }
    }

    func fail(_ message: String) {
        if testing {
            FileHandle.standardError.write(Data((message + "\n").utf8))
            servers.values.forEach { $0.stop() }
            exit(1)
        }
        model.report(Failure(message))
        if windows.isEmpty { welcome(nil) }
    }
    @objc func checkForAppUpdates(_ sender: Any?) { Updates.shared.check() }

    private func makeMenu() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [(String, String, String)]) {
            let sub = NSMenu(title: L(title))
            bar.addItem(withTitle: L(title), action: nil, keyEquivalent: "").submenu = sub
            for (name, action, key) in items {
                let item = sub.addItem(withTitle: L(name), action: Selector(action), keyEquivalent: key)
                if action == "welcome:" { item.keyEquivalentModifierMask = [.command,.shift] }
                if item.action == #selector(NSApplication.terminate(_:)) {
                    item.keyEquivalentModifierMask = [.command, .option]
                }
            }
        }
        menu("mdview", [("About mdview", "showAbout:", ""), ("Check for Updates…", "checkForAppUpdates:", ""), ("Settings…", "settings:", ","), ("Test Notification", "testNotification:", ""), ("Hide mdview", "hide:", "h"), ("Quit mdview", "terminate:", "q")])
        menu("File", [("Welcome", "welcome:", "n"), ("Open Folder…", "openFolder:", "o"),
                      ("New Document…", "newDocument:", ""), ("New Workspace Wizard…","startWizard:",""),
                      ("New Workspace…", "newWorkspace:", ""), ("Clone Repository…", "cloneFolder:", ""),
                      ("Source Control…", "sourceControl:", ""), ("Research Setup…", "researchSetup:", ""), ("Review Research Structure in Chat…", "reviewCurrent:", ""), ("New Window", "newViewer:", "n"), ("Close", "performClose:", "w")])
        menu("Edit", [("Undo", "undo:", "z"), ("Redo", "redo:", "Z"),
                      ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
                      ("Select All", "selectAll:", "a"), ("Find…", "findInPane:", "f")])
        menu("Window", [("Minimize", "performMiniaturize:", "m"), ("Zoom", "performZoom:", "")])
        NSApp.mainMenu = bar
        NSApp.windowsMenu = bar.items.last?.submenu
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: L("OK"))
        alert.addButton(withTitle: L("Cancel"))
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        completionHandler(panel.runModal() == .OK ? panel.urls : nil)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        if (error as NSError).code == NSURLErrorCancelled { return }
        if testing { return fail(error.localizedDescription) }
        NSAlert(error: error).runModal()
    }

    // AppKit close and quit can bypass the page's browser beforeunload dialog.
    func canDiscard(_ targets: [NSWindow]) async -> Bool {
        let check = """
            (() => {
                const pages = [document, ...Array.from(document.querySelectorAll(
                    '#doc-frame, #chat-frame'), frame => frame.contentDocument)];
                return pages.some(page => {
                    const editor = page?.getElementById('editor');
                    const prompt = page?.getElementById('interview-prompt');
                    return (editor && editor.value !== editor.defaultValue)
                        || page?.getElementById('interview-setup')?.dataset.dirty === 'true'
                        || (prompt && prompt.value !== prompt.defaultValue)
                        || !!page?.getElementById('chat-input')?.value
                        || !!page?.querySelector('#chat-attach > *');
                });
            })()
            """
        for window in targets {
            guard let view = (window.contentView as? WKWebView) ?? interviewSession(window)?.view, view.url != nil else { continue }
            let dirty = try? await view.evaluateJavaScript(check) as? Bool
            if dirty == false { continue }
            window.makeKeyAndOrderFront(nil)
            let alert = NSAlert()
            alert.messageText = L(dirty == nil ? "Cannot check unsaved work." : "You have an unsaved document or draft.")
            alert.informativeText = L("Closing will discard unsaved changes.")
            alert.addButton(withTitle: L("Cancel"))
            alert.addButton(withTitle: L("Discard and Close"))
            if alert.runModal() != .alertSecondButtonReturn { return false }
        }
        return true
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        guard contexts[sender] != nil || interviewSession(sender) != nil else { return true }
        guard !checkingClose else { return false }
        checkingClose = true
        Task {
            let allowed = await canDiscard([sender])
            checkingClose = false
            if allowed { sender.close() }
        }
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let targets = windows + interviewViews.keys.compactMap { panels["interview"+$0] }
        if testing || quitting || targets.isEmpty { return .terminateNow }
        guard !checkingClose else { return .terminateCancel }
        checkingClose = true
        Task {
            let allowed = await canDiscard(targets)
            checkingClose = false
            sender.reply(toApplicationShouldTerminate: allowed)
        }
        return .terminateLater
    }

}

@main
enum ApplicationMain {
    @MainActor static func main() {
        let app = NSApplication.shared
        let viewer = Viewer()
        app.setActivationPolicy(.regular)
        app.delegate = viewer
        withExtendedLifetime(viewer) { app.run() }
    }
}
