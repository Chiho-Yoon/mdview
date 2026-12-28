import SwiftUI
import AppKit

struct WorkspaceBar: View {
    let space: Workspace
    let setup: Bool
    @ObservedObject var model: Model
    @State private var gitLabel = "Git"

    var body: some View {
        HStack(spacing:12) {
            Spacer(minLength:0)
            if !model.latest(space).trusted {
                Button("Trust…") { model.run { _ = try await model.setTrust(space,enabled:true) } }
                    .help("Allow AI and Git in this folder")
            }
            if setup {
                Button("Review Structure") { model.app?.reviewSuggestion(space) }
                    .help("Preview the last JSON layout proposed in this chat")
            }
            Menu {
                Button("Open Folder…") { model.app?.openFolder(nil) }
                Button("New Workspace…") { model.app?.newWorkspace(nil) }
                Button("Clone Repository…") { model.app?.cloneFolder(nil) }
                Divider()
                ForEach(model.visible.prefix(12)) { item in
                    Button(item.title) { model.open(path:item.root) }.help(item.root)
                }
            } label: { Image(systemName:"folder") }
            .fixedSize().help("Workspaces")
            Button("Projects") { model.app?.showProjects(space) }
            Button { model.app?.showGit(space) } label: {
                Label(gitLabel,systemImage:"arrow.triangle.branch").lineLimit(1).truncationMode(.middle)
            }.help("Source Control").frame(maxWidth:115)
            Button { model.app?.settings(nil) } label: { Image(systemName:"gearshape") }.help("Settings")
        }
        .buttonStyle(.borderless).controlSize(.small).padding(.trailing,10)
        .task(id:model.latest(space).trusted) {
            guard !Backend.smoke, model.latest(space).trusted, !(model.tools["git"]?["path"] as? String ?? "").isEmpty else {
                gitLabel = "Git"
                return
            }
            while !Task.isCancelled {
                if let status = try? await Backend.call("git", ["id":space.id,"action":"summary"]),
                   let branch = status["branch"] as? String, let count = status["count"] as? Int {
                    gitLabel = (branch.isEmpty ? "Git" : branch) + (count > 0 ? " · \(count)" : "")
                } else { gitLabel = "Git" }
                do { try await Task.sleep(for:.seconds(20)) } catch { return }
            }
        }
    }
}

struct Welcome: View {
    @ObservedObject var model: Model
    var body: some View {
        HStack(spacing:0) {
            VStack(spacing:14) {
                Spacer()
                Image(nsImage: NSApp.applicationIconImage).resizable().frame(width:92,height:92)
                Text("MDView").font(.system(size:32,weight:.semibold))
                Text("Your documents and AI, together.").foregroundStyle(.secondary)
                Spacer().frame(height:6)
                VStack(spacing:9) {
                    welcomeButton("Open Folder…","folder") { model.app?.openFolder(nil) }
                    welcomeButton("New Workspace…","square.and.pencil") { model.app?.newWorkspace(nil) }
                    welcomeButton("Clone Repository…","arrow.down.circle") { model.app?.cloneFolder(nil) }
                }
                Button("Set Up AI Assistants…") { model.app?.showSettings(section:"AI Assistants") }
                    .buttonStyle(.link).padding(.top,6)
                Spacer()
            }.frame(minWidth:345,maxWidth:.infinity).padding(18)
            Divider()
            VStack(alignment:.leading,spacing:12) {
                Text("Recent Workspaces").font(.headline)
                if model.visible.isEmpty {
                    Text("Open a folder to get started. You can read and edit documents without signing in.")
                        .foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                    Spacer()
                } else {
                    ScrollView {
                        LazyVStack(alignment:.leading,spacing:5) {
                            ForEach(model.visible) { item in
                                Button { model.open(path:item.root) } label: {
                                    HStack {
                                        Image(systemName:"folder.fill").font(.title2).foregroundStyle(.blue)
                                        VStack(alignment:.leading,spacing:3) {
                                            Text(item.title).fontWeight(.medium)
                                            Text((item.root as NSString).abbreviatingWithTildeInPath)
                                                .font(.caption).foregroundStyle(.secondary).truncationMode(.middle)
                                        }.lineLimit(1)
                                        Spacer()
                                    }.contentShape(Rectangle()).padding(.vertical,7)
                                }.buttonStyle(.plain).help(item.root)
                                    .contextMenu { Button("Remove from Recents") { model.hideRecent(item) } }
                            }
                        }
                    }
                }
                Button("Manage Workspaces…") { model.app?.showSettings(section:"Workspaces") }.buttonStyle(.link)
            }.padding(24).frame(minWidth:250,maxWidth:.infinity,maxHeight:.infinity,alignment:.topLeading)
                .background(.quaternary.opacity(0.45))
        }
    }

    func welcomeButton(_ label:String, _ icon:String, action:@escaping () -> Void) -> some View {
        Button(action:action) {
            HStack { Label(label,systemImage:icon); Spacer() }.frame(width:218).padding(4)
        }
    }
}

struct SetupPicker: View {
    @ObservedObject var model: Model
    @Binding var mode: String
    @Binding var provider: String
    var body: some View {
        Picker("How should MDView set up your research?",selection:$mode) {
            Text("Standard research template").tag("standard")
                .help("Keep a shared guide, handoffs, project goals, status, data and reports in one workspace.")
            if model.structure != model.builtin { Text("My saved structure").tag("saved") }
            Text("Design in Plan mode").tag("plan")
            Text("Design in Chat").tag("chat")
        }.pickerStyle(.radioGroup)
            .onAppear {
                if model.structure != model.builtin { mode = "saved" }
                if !model.providerEnabled("codex") && model.providerEnabled("claude") { provider="claude" }
            }
        if ["plan","chat"].contains(mode) {
            Picker("Assistant",selection:$provider) {
                Text("Codex").tag("codex")
                Text("Claude Code").tag("claude")
            }.pickerStyle(.segmented)
            Text("Start with a draft prompt. Review the proposed structure before creating files.")
                .font(.caption).foregroundStyle(.secondary)
        } else {
            Text("Preview shared guidance, project templates and Git exclusions before applying.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct NewWorkspace: View {
    @ObservedObject var model: Model
    let clone: Bool
    init(model:Model,clone:Bool,research:Bool = false) {
        self.model=model
        self.clone=clone
        _research=State(initialValue:research)
    }
    @State private var name = ""
    @State private var parent = FileManager.default.urls(for:.documentDirectory,in:.userDomainMask).first!.path
    @State private var research = false
    @State private var mode = "standard"
    @State private var provider = "codex"
    @State private var git = false
    @State private var github = false
    @State private var repo = ""
    @State private var url = ""
    @State private var busy = false
    var body: some View {
        VStack {
            Form {
                Section("Location") {
                    if clone {
                        TextField("Repository URL",text:$url,prompt:Text("https://github.com/owner/name.git"))
                            .onChange(of:url) { _, new in
                                if let tail = new.split(separator:"/").last {
                                    name = String(tail).replacingOccurrences(of:"\\.git$",with:"",options:.regularExpression)
                                }
                            }
                    }
                    TextField("Folder name",text:$name,prompt:Text("My Research"))
                    LabeledContent("Location") {
                        Text((parent as NSString).abbreviatingWithTildeInPath).lineLimit(1).truncationMode(.middle)
                        Button("Browse…") { if let folder = model.chooseFolder("Choose") { parent = folder } }
                    }
                }
                if clone {
                    Section {
                        Text("Clones open with AI and repository commands disabled until you trust the folder.")
                        Button("Git & GitHub Settings…") { model.app?.showSettings(section:"Git & GitHub") }
                    }
                } else {
                    Section {
                        Picker("Workspace type",selection:$research) {
                            Text("General").tag(false)
                            Text("Research").tag(true)
                        }.pickerStyle(.segmented)
                        if research { SetupPicker(model:model,mode:$mode,provider:$provider) }
                        else { Text("An empty folder. Add a research structure at any time.").foregroundStyle(.secondary) }
                    }
                    Section("Version Control") {
                        Toggle("Initialize a Git repository",isOn:$git).onChange(of:git) { _, enabled in if !enabled { github=false } }
                        Toggle("Create a private GitHub repository",isOn:$github).onChange(of:github) { _, enabled in
                            if enabled { git = true; repo = name.replacingOccurrences(of:" ",with:"-") }
                        }
                        if github { TextField("Repository name",text:$repo) }
                    }
                }
            }.formStyle(.grouped)
            HStack {
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                Button("Cancel") { model.app?.panels["create"]?.close() }.keyboardShortcut(.cancelAction)
                Button(clone ? "Clone" : "Create") { start() }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(name.isEmpty || (clone && url.isEmpty) || (github && repo.isEmpty))
            }.padding([.horizontal,.bottom],18)
        }.disabled(busy)
    }

    func start() {
        if !clone && research && ["plan","chat"].contains(mode) && !model.providerEnabled(provider) {
            model.app?.showSettings(section:"AI Assistants")
            return
        }
        if github && !model.providerEnabled("gh") {
            model.app?.showSettings(section:"Git & GitHub")
            return
        }
        if github && !model.confirm("Create a private GitHub repository?", repo + " will be created under the account connected to GitHub CLI. No files will be pushed.", "Create") { return }
        busy = true
        model.run {
            defer { busy = false }
            let response = try await Backend.call(clone ? "clone" : "new", ["parent":parent,"name":name,"url":url])
            guard let space = Workspace(response) else { throw Failure("Workspace creation failed.") }
            try await model.refresh()
            model.app?.panels["create"]?.close()
            var setupError: Error?
            if !clone && git {
                do {
                    _ = try await Backend.call("git", ["id":space.id,"action":"init"])
                    if github { _ = try await Backend.call("git", ["id":space.id,"action":"github","name":repo]) }
                } catch { setupError = error }
            }
            if research && ["plan","chat"].contains(mode) {
                model.assist(space,mode:mode,provider:provider)
            } else {
                model.app?.open(space)
                if research { model.app?.showLayout(space,draft:mode == "standard" ? model.builtin : model.structure,useDefault:false) }
            }
            if let setupError { throw Failure("Your folder was created. Git setup needs attention.\n" + setupError.localizedDescription) }
        }
    }
}
