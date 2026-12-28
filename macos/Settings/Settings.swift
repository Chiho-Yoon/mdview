import SwiftUI
import AppKit

struct SettingsView: View {
    @ObservedObject var model: Model
    @State var selection: String
    @AppStorage("reopenLast") var reopenLast = false
    @AppStorage("hideChat") var hideChat = false
    @AppStorage("theme") var theme = "System"
    @AppStorage("font") var font = "System"
    @AppStorage("fontSize") var fontSize = 16
    @AppStorage("alerts") var alerts = true
    @AppStorage("sound") var sound = true
    @AppStorage("alertTone") var alertTone = "Bubble"
    @State private var provider = "codex"
    @State private var usage = [String:String]()
    let sections = ["General","Appearance","AI Assistants","Git & GitHub","Research","Workspaces","Notifications","Privacy & Storage","Advanced","About"]
    let icons = ["gearshape","paintpalette","bubble.left.and.bubble.right","arrow.triangle.branch","books.vertical","folder","bell","lock","terminal","info.circle"]

    var body: some View {
        HStack(spacing:0) {
            List(sections.indices,id:\.self,selection:$selection) { i in
                Label(sections[i],systemImage:icons[i]).tag(sections[i]).padding(.vertical,4)
            }.listStyle(.sidebar).frame(width:202)
            Divider()
            VStack(alignment:.leading,spacing:0) {
                Text(selection).font(.title2.bold()).padding([.horizontal,.top],20)
                Form {
                    switch selection {
                    case "General":
                        Toggle("Reopen the last workspace on startup",isOn:$reopenLast)
                        Toggle("Start with the chat panel hidden",isOn:$hideChat)
                        Button("Show Welcome") { model.app?.welcome(nil) }
                        Text("Close a window with ⌘W. Use ⌘⌥Q to quit MDView and stop its document servers. End running AI processes separately in Chat.")
                    case "Appearance":
                        Picker("Theme",selection:$theme) {
                            ForEach(["System","Light","Dark"],id:\.self) { Text($0).tag($0) }
                        }.onChange(of:theme) { _,_ in model.app?.appearance() }
                        Picker("Font",selection:$font) {
                            ForEach(["System","Serif","Monospaced"],id:\.self) { Text($0).tag($0) }
                        }.onChange(of:font) { _,_ in model.app?.appearance() }
                        Stepper("Text size   \(fontSize) pt",value:$fontSize,in:12...24)
                            .onChange(of:fontSize) { _,_ in model.app?.appearance() }
                        Text("Drag a divider to resize its panel. Click it to hide or show the panel. Widths are saved per workspace.")
                    case "AI Assistants":
                        Text("Each assistant uses its own official CLI. Connecting lets MDView run it in trusted folders. Messages and attachments may be sent to the provider.")
                        ToolRow(model:model,tool:"codex",title:"Codex")
                        ToolRow(model:model,tool:"claude",title:"Claude Code")
                    case "Git & GitHub":
                        ToolRow(model:model,tool:"git",title:"Git")
                        ToolRow(model:model,tool:"gh",title:"GitHub CLI")
                        if let space = model.app?.current {
                            Button("Source Control — " + space.title) { model.app?.showGit(space) }
                        }
                        Text("Set the author name and email per repository in Source Control. GitHub repositories created here are private. Push is always a separate action.")
                    case "Research":
                        Section("Default structure") {
                            Text("Choose the standard template or design a new layout in Plan mode or Chat. Saving a default never changes existing research files.")
                            Button("Edit My Structure…") { model.app?.showLayout(nil,draft:model.structure,useDefault:true) }
                            Button("Reset to Standard…") {
                                if model.confirm("Reset the research default?", "Use the standard research template for future workspaces. Existing projects and files stay unchanged.", "Reset Default") {
                                    model.run {
                                        _ = try await Backend.call("default",["layout":model.builtin])
                                        try await model.refresh()
                                    }
                                }
                            }
                            DisclosureGroup("View default structure") {
                                Text(model.structure).textSelection(.enabled).font(.system(.caption,design:.monospaced))
                            }
                        }
                        Section("Design with an assistant") {
                            Picker("Assistant",selection:$provider) {
                                Text("Codex").tag("codex")
                                Text("Claude Code").tag("claude")
                            }
                            HStack {
                                Button("Design in Plan Mode") { model.assist(model.app?.current,mode:"plan",provider:provider,editDefault:true) }
                                Button("Design in Chat") { model.assist(model.app?.current,mode:"chat",provider:provider,editDefault:true) }
                            }
                            Text("Send the prepared prompt, then choose Review Structure to save a new default. This leaves the current folder unchanged.")
                        }
                        if let item = model.app?.current { Button("Manage " + item.title + "…") { model.app?.showProjects(item) } }
                    case "Workspaces":
                        Button("Open Folder…") { model.app?.openFolder(nil) }
                        Text("Hiding a folder from Recents keeps its chats and preferences. Open it again to restore the entry.")
                        ForEach(model.recent) { item in
                            Section(item.title) {
                                Text(item.root).textSelection(.enabled)
                                HStack {
                                    Button("Open") { model.open(path:item.root) }
                                    Button("Projects…") { model.app?.showProjects(item) }
                                    Button("Reconnect…") {
                                        if let path = model.chooseFolder("Reconnect") { model.open(path:path,reconnect:item.id) }
                                    }
                                    Button(item.trusted ? "Remove Trust…" : "Trust…") { model.run { _ = try await model.setTrust(item,enabled:!item.trusted) } }
                                }
                                if !item.hidden { Button("Remove from Recents") { model.hideRecent(item) } }
                            }
                        }
                    case "Notifications":
                        Toggle("Show approval and question alerts",isOn:$alerts).onChange(of:alerts) { _,_ in model.app?.requestNotifications() }
                        Toggle("Play a sound",isOn:$sound).disabled(!alerts)
                        Picker("Sound",selection:$alertTone) {
                            Text("Bubble").tag("Bubble")
                            Text("System Default").tag("System")
                        }.disabled(!alerts || !sound)
                        Button("Test Notification") { model.app?.testNotification(nil) }.disabled(!alerts)
                    case "Privacy & Storage":
                        Text("Chats and uploads are stored separately for each workspace. Use Chat List → Trash to restore or remove records. After 30 days, MDView removes its own trashed data. External CLI files stay under the CLI’s control.")
                        ForEach(model.recent) { item in
                            LabeledContent(item.title) {
                                Text(usage[item.id] ?? "—")
                                Button("Show in Finder") {
                                    NSWorkspace.shared.open(Backend.support.appendingPathComponent("workspaces/" + item.id))
                                }
                            }.task {
                                if let info = try? await Backend.call("storage",["id":item.id]), let size = info["size"] as? Int {
                                    usage[item.id] = ByteCountFormatter.string(fromByteCount:Int64(size),countStyle:.file)
                                }
                            }
                        }
                    case "Advanced":
                        Text("Use automatic discovery or choose an executable you trust. Changing a path disconnects the tool.")
                        ForEach(["codex","claude","git","gh"],id:\.self) { name in
                            LabeledContent(name) {
                                Text(model.tools[name]?["path"] as? String ?? "").lineLimit(1).truncationMode(.middle)
                                Button("Choose…") {
                                    let picker = NSOpenPanel()
                                    if picker.runModal() == .OK, let file = picker.url { model.tool(name,action:"path",path:file.path) }
                                }
                                Button("Auto") { model.tool(name,action:"path",path:"") }
                            }
                        }
                        LabeledContent("Document servers",value:String(model.app?.servers.count ?? 0))
                        Text("Application data\n" + Backend.support.path).textSelection(.enabled)
                    default:
                        Text("MDView " + (Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? ""))
                        Text("Your documents and AI, together.")
                        Button("View License") { NSWorkspace.shared.open(Backend.resources.appendingPathComponent("LICENSE")) }
                        Button("Third-Party Notices") { NSWorkspace.shared.open(Backend.resources.appendingPathComponent("THIRD_PARTY_NOTICES.md")) }
                        if let page = Bundle.main.object(forInfoDictionaryKey:"ReleaseURL") as? String, let url=URL(string:page),url.scheme=="https" {
                            Link("Check Releases",destination:url)
                        } else { Text("Local build · Updates are installed manually.") }
                    }
                }.formStyle(.grouped).id(selection)
            }
        }
    }
}

struct ToolRow: View {
    @ObservedObject var model: Model
    let tool: String
    let title: String
    @State private var modelName = ""
    var body: some View {
        let found = !(model.tools[tool]?["path"] as? String ?? "").isEmpty
        let connected = model.providerEnabled(tool)
        Section {
            HStack {
                Circle().fill(connected ? Color.green : Color.secondary).frame(width:8,height:8)
                Text(title).font(.headline)
                Spacer()
                Text(connected ? (tool == "git" ? "Ready" : "Connected") : (found ? "Installed" : "Not Installed"))
                    .foregroundStyle(.secondary)
                if model.tasks.contains(tool) { ProgressView().controlSize(.small) }
            }
            if let status = model.statuses[tool] { Text(status).font(.caption).foregroundStyle(.secondary) }
            HStack {
                if !found { Button("Install…") { model.tool(tool,action:"install") } }
                else {
                    Button(connected || tool=="git" ? "Check Status" : "Connect") { model.tool(tool,action:"connect") }
                    if tool != "git" {
                        if connected {
                            Button("Disconnect") { model.tool(tool,action:"disconnect") }
                            Button("Sign Out…") { model.tool(tool,action:"logout") }
                        } else {
                            Button("Sign In…") { model.tool(tool,action:"login") }
                        }
                    }
                }
            }
            if tool == "codex" || tool == "claude" {
                let modes = tool == "codex" ? ["read-only","plan","workspace-write","auto-review"] : ["manual","plan","acceptEdits","auto"]
                Picker("Default permission",selection:Binding(get:{model.defaults[tool+"Mode"] ?? modes[0]},
                    set:{model.configure(tool+"Mode",$0)})) {
                    ForEach(modes,id:\.self) { mode in
                        Text(mode == "acceptEdits" ? "Accept Edits" : mode.replacingOccurrences(of:"-",with:" ").capitalized).tag(mode)
                    }
                }
                if tool=="claude" {
                    Picker("Default model",selection:Binding(get:{model.defaults["claudeModel"] ?? "default"},
                                                             set:{model.configure("claudeModel",$0)})) {
                        ForEach(["default","opus","fable","sonnet","haiku"],id:\.self) { Text($0.capitalized).tag($0) }
                    }
                } else {
                    HStack {
                        TextField("Default model ID",text:$modelName,prompt:Text("CLI default")).textFieldStyle(.roundedBorder)
                        Button("Save") { model.configure("codexModel",modelName) }
                    }.onAppear { modelName=model.defaults["codexModel"] ?? "" }
                }
            }
        }.disabled(model.tasks.contains(tool))
    }
}

extension Model {
    func watchTerminal(_ name: String, attempt: String, signingIn: Bool) {
        let result = Backend.support.appendingPathComponent("tools/" + name + ".result")
        loginWatch[name] = Task { [weak self] in
            for _ in 0..<300 {
                do { try await Task.sleep(for:.seconds(1)) } catch { return }
                guard let self, !Task.isCancelled else { return }
                if let line = try? String(contentsOf:result,encoding:.utf8),
                   line.hasPrefix(attempt + " "), line.hasSuffix("\n") {
                    self.loginWatch[name] = nil
                    if line != attempt + " 0\n" {
                        self.statuses[name] = "The CLI did not finish. Check Terminal and try again."
                    } else if signingIn {
                        self.tool(name,action:"connect")
                    } else {
                        self.statuses[name] = "Signed out."
                    }
                    return
                }
            }
            self?.statuses[name] = "Check Terminal. Click Connect to verify your sign-in."
        }
    }

    func configure(_ key: String, _ value: String) {
        run {
            _ = try await Backend.call("configure",["values":[key:value]])
            try await self.refresh()
        }
    }

    func tool(_ name: String, action: String, path: String = "") {
        if action == "install" && !confirm("Install \(name)?", name == "git" ? "Start the Apple Command Line Tools installer." : "Download a verified release from the official publisher into MDView’s Tools folder. The provider’s terms apply.", "Install") { return }
        if action == "logout" && !confirm("Sign out of \(name)?","This signs out the shared local CLI and may affect other applications. Choose Disconnect instead to keep your CLI login.", "Sign Out") { return }
        if action == "login" && !confirm("Open the official login for \(name)?","Complete sign-in in Terminal and the browser. This can change the account used by other apps using this CLI.", "Sign In") { return }
        loginWatch.removeValue(forKey:name)?.cancel()
        tasks.insert(name)
        run {
            defer { self.tasks.remove(name) }
            let result: JSON
            do {
                result = try await Backend.call("tool",["tool":name,"action":action,"path":path])
            } catch {
                try? await self.refresh()
                self.app?.refreshConnections()
                throw error
            }
            if action == "connect" {
                let suffix = result["enabled"] as? Bool == true ? "" : " · Sign in to continue."
                let account = result["account"] as? String ?? ""
                self.statuses[name] = (result["version"] as? String ?? "") + (account.isEmpty ? "" : " · " + account) + suffix
            } else if (action == "login" || action == "logout"), let attempt = result["attempt"] as? String {
                self.statuses[name] = action == "login" ? "Finish signing in through Terminal and your browser." : "Finish signing out in Terminal."
                self.watchTerminal(name,attempt:attempt,signingIn:action == "login")
            } else if action == "install" {
                self.statuses[name] = name == "git" ? "Finish installation, then reopen Settings." : "Installed. Click Connect to check your login."
            } else { self.statuses[name] = nil }
            try await self.refresh()
            self.app?.refreshConnections()
        }
    }
}
