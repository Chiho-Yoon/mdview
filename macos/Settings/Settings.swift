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
                Label(L(sections[i]),systemImage:icons[i]).tag(sections[i]).padding(.vertical,4)
            }.listStyle(.sidebar).frame(width:202)
            Divider()
            VStack(alignment:.leading,spacing:0) {
                Text(L(selection)).font(.title2.bold()).padding([.horizontal,.top],20)
                Form {
                    switch selection {
                    case "General":
                        Picker(L("Language"),selection:Binding(get:{model.language.isEmpty ? "en" : model.language},set:{ code in
                            model.run { try await model.chooseLanguage(code) }
                        })) {
                            Text("English").tag("en")
                            Text("한국어").tag("ko")
                        }
                        Text(L("New pages use the selected language. Reopen existing workspaces after saving edits to update every label."))
                        Button(L("New Workspace Wizard…")) { model.app?.startWizard(nil) }
                        Toggle(L("Reopen the last workspace on startup"),isOn:$reopenLast)
                        Toggle(L("Start with the chat panel hidden"),isOn:$hideChat)
                        Button(L("Show Welcome")) { model.app?.welcome(nil) }
                        Text(L("Close a window with ⌘W. Use ⌘⌥Q to quit MDView and stop its document servers. End running AI processes separately in Chat."))
                    case "Appearance":
                        Picker(L("Theme"),selection:$theme) {
                            ForEach(["System","Light","Dark"],id:\.self) { Text(L($0)).tag($0) }
                        }.onChange(of:theme) { _,_ in model.app?.appearance() }
                        Picker(L("Font"),selection:$font) {
                            ForEach(["System","Serif","Monospaced"],id:\.self) { Text(L($0)).tag($0) }
                        }.onChange(of:font) { _,_ in model.app?.appearance() }
                        Stepper(L("Text size   {0} pt",String(fontSize)),value:$fontSize,in:12...24)
                            .onChange(of:fontSize) { _,_ in model.app?.appearance() }
                        Text(L("Drag a divider to resize its panel. Click it to hide or show the panel. Widths are saved per workspace."))
                    case "AI Assistants":
                        Text(L("Each assistant uses its own official CLI. Connecting lets MDView run it in trusted folders. Messages and attachments may be sent to the provider."))
                        ToolRow(model:model,tool:"codex",title:"Codex")
                        ToolRow(model:model,tool:"claude",title:"Claude Code")
                    case "Git & GitHub":
                        ToolRow(model:model,tool:"git",title:"Git")
                        ToolRow(model:model,tool:"gh",title:"GitHub CLI")
                        if let space = model.app?.current {
                            Button(L("Source Control") + " — " + space.title) { model.app?.showGit(space) }
                        }
                        Text(L("Set the author name and email per repository in Source Control. GitHub repositories created here are private. Push is always a separate action."))
                    case "Research":
                        Section(L("Default structure")) {
                            Text(L("Choose the standard template or design a new layout in Plan mode or Chat. Saving a default never changes existing research files."))
                            Button(L("Edit My Structure…")) { model.app?.showLayout(nil,draft:model.structure,useDefault:true) }
                            Button(L("Reset to Standard…")) {
                                if model.confirm("Reset the research default?", "Use the standard research template for future workspaces. Existing projects and files stay unchanged.", "Reset Default") {
                                    model.run {
                                        _ = try await Backend.call("default",["layout":model.builtin])
                                        try await model.refresh()
                                    }
                                }
                            }
                            DisclosureGroup(L("View default structure")) {
                                Text(model.structure).textSelection(.enabled).font(.system(.caption,design:.monospaced))
                            }
                        }
                        Section(L("Design with an assistant")) {
                            Picker(L("Assistant"),selection:$provider) {
                                Text("Codex").tag("codex")
                                Text("Claude Code").tag("claude")
                            }
                            HStack {
                                Button(L("Design in Plan Mode")) { model.assist(model.app?.current,mode:"plan",provider:provider,editDefault:true) }
                                Button(L("Design in Chat")) { model.assist(model.app?.current,mode:"chat",provider:provider,editDefault:true) }
                            }
                            Text(L("Send the prepared prompt, then choose Review Structure to save a new default. This leaves the current folder unchanged."))
                        }
                        if let item = model.app?.current { Button(L("Workspace Structure…") + " — " + item.title) { model.app?.showResearch(item) } }
                    case "Workspaces":
                        Button(L("Open Folder…")) { model.app?.openFolder(nil) }
                        Text(L("Hiding a folder from Recents keeps its chats and preferences. Open it again to restore the entry."))
                        ForEach(model.recent) { item in
                            Section(item.title) {
                                Text(item.root).textSelection(.enabled)
                                HStack {
                                    Button(L("Open")) { model.open(path:item.root) }
                                    Button(L("Research Setup…")) { model.app?.showResearch(item) }
                                    Button(L("Reconnect…")) {
                                        if let path = model.chooseFolder("Reconnect") { model.open(path:path,reconnect:item.id) }
                                    }
                                    Button(L(item.trusted ? "Remove Trust…" : "Trust…")) { model.run { _ = try await model.setTrust(item,enabled:!item.trusted) } }
                                }
                                if !item.hidden { Button(L("Remove from Recents")) { model.hideRecent(item) } }
                            }
                        }
                    case "Notifications":
                        Toggle(L("Show approval and question alerts"),isOn:$alerts).onChange(of:alerts) { _,_ in model.app?.requestNotifications() }
                        Toggle(L("Play a sound"),isOn:$sound).disabled(!alerts)
                        Picker(L("Sound"),selection:$alertTone) {
                            Text(L("Bubble")).tag("Bubble")
                            Text(L("System Default")).tag("System")
                        }.disabled(!alerts || !sound)
                        Button(L("Test Notification")) { model.app?.testNotification(nil) }.disabled(!alerts)
                    case "Privacy & Storage":
                        Text(L("Chats and uploads are stored separately for each workspace. Use Chat List → Trash to restore or remove records. After 30 days, MDView removes its own trashed data. External CLI files stay under the CLI’s control."))
                        Text(L("Codex uses your CLI login and keeps new local chats separate from the desktop app. Earlier shared chats are read-only here."))
                        Text(L("Template design chats stay out of Chat List and Trash. Applying or saving the design deletes its temporary chats and attachments."))
                        ForEach(model.recent) { item in
                            LabeledContent(item.title) {
                                Text(usage[item.id] ?? "—")
                                Button(L("Show in Finder")) {
                                    NSWorkspace.shared.open(Backend.support.appendingPathComponent("workspaces/" + item.id))
                                }
                            }.task {
                                if let info = try? await Backend.call("storage",["id":item.id]), let size = info["size"] as? Int {
                                    usage[item.id] = ByteCountFormatter.string(fromByteCount:Int64(size),countStyle:.file)
                                }
                            }
                        }
                    case "Advanced":
                        Text(L("Use automatic discovery or choose an executable you trust. Changing a path disconnects the tool."))
                        ForEach(["codex","claude","git","gh"],id:\.self) { name in
                            LabeledContent(name) {
                                Text(model.tools[name]?["path"] as? String ?? "").lineLimit(1).truncationMode(.middle)
                                Button(L("Choose…")) {
                                    let picker = NSOpenPanel()
                                    if picker.runModal() == .OK, let file = picker.url { model.tool(name,action:"path",path:file.path) }
                                }
                                Button(L("Auto")) { model.tool(name,action:"path",path:"") }
                            }
                        }
                        LabeledContent(L("Document servers"),value:String(model.app?.servers.count ?? 0))
                        Text(L("Application data")+"\n"+Backend.support.path).textSelection(.enabled)
                    default:
                        HStack(spacing:14) {
                            AppLogo(size:66)
                            VStack(alignment:.leading,spacing:5) {
                                Text("MDView " + (Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? ""))
                                    .font(.title2.bold())
                                Text(L("Your documents and AI, together.")).foregroundStyle(.secondary)
                            }
                        }.padding(.vertical,6)
                        Button(L("View License")) { NSWorkspace.shared.open(Backend.resources.appendingPathComponent("LICENSE")) }
                        Button(L("Third-Party Notices")) { NSWorkspace.shared.open(Backend.resources.appendingPathComponent("THIRD_PARTY_NOTICES.md")) }
                        if let page = Bundle.main.object(forInfoDictionaryKey:"ReleaseURL") as? String, let url=URL(string:page),url.scheme=="https" {
                            Link(L("Check Releases"),destination:url)
                        } else { Text(L("Local build · Updates are installed manually.")) }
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
                Text(L(connected ? (tool == "git" ? "Ready" : "Connected") : (found ? "Installed" : "Not Installed")))
                    .foregroundStyle(.secondary)
                if model.tasks.contains(tool) { ProgressView().controlSize(.small) }
            }
            if let status = model.statuses[tool] { Text(status).font(.caption).foregroundStyle(.secondary) }
            if connected, let account = model.accounts[tool], !account.isEmpty {
                Text(account).textSelection(.enabled)
            }
            HStack {
                if model.loginWatch[tool] != nil {
                    Button(L("Stop Waiting")) { model.cancelWatch(tool) }
                } else if !found { Button(L("Install…")) { model.tool(tool,action:"install") } }
                else {
                    Button(L(connected || tool=="git" ? "Check Status" : "Connect")) { model.tool(tool,action:"connect") }
                    if tool != "git" {
                        if connected {
                            Button(L("Disconnect")) { model.tool(tool,action:"disconnect") }
                            if tool != "gh" { Button(L("Switch Account")) { model.tool(tool,action:"switch") } }
                            Button(L("Sign Out…")) { model.tool(tool,action:"logout") }
                        } else {
                            Button(L("Sign In…")) { model.tool(tool,action:"login") }
                        }
                    }
                }
            }
            if tool == "codex" || tool == "claude" {
                let modes = tool == "codex" ? ["read-only","plan","workspace-write","auto-review"] : ["manual","plan","acceptEdits","auto"]
                Picker(L("Default permission"),selection:Binding(get:{model.defaults[tool+"Mode"] ?? modes[0]},
                    set:{model.configure(tool+"Mode",$0)})) {
                    ForEach(modes,id:\.self) { mode in
                        Text(L(mode == "acceptEdits" ? "Accept Edits" : mode.replacingOccurrences(of:"-",with:" ").capitalized)).tag(mode)
                    }
                }
                if tool=="claude" {
                    Picker(L("Default model"),selection:Binding(get:{model.defaults["claudeModel"] ?? "default"},
                                                             set:{model.configure("claudeModel",$0)})) {
                        ForEach(["default","opus","fable","sonnet","haiku"],id:\.self) { Text(L($0.capitalized)).tag($0) }
                    }
                } else {
                    HStack {
                        TextField(L("Default model ID"),text:$modelName,prompt:Text(L("CLI default"))).textFieldStyle(.roundedBorder)
                        Button(L("Save")) { model.configure("codexModel",modelName) }
                    }.onAppear { modelName=model.defaults["codexModel"] ?? "" }
                }
            }
        }.disabled(model.tasks.contains(tool))
        .onAppear { if tool != "git" { model.checkAccounts([tool]) } }
    }
}
