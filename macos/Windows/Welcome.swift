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
                Button(L("Trust…")) { model.run { _ = try await model.setTrust(space,enabled:true) } }
                    .help(L("Allow AI and Git in this folder"))
            }
            if setup {
                Button(L("Review Structure")) { model.app?.reviewSuggestion(space) }
                    .help(L("Preview the last JSON layout proposed in this chat"))
            }
            Menu {
                Button(L("Welcome")) { model.app?.welcome(nil) }
                Button(L("New Workspace Wizard…")) { model.app?.startWizard(nil) }
                Button(L("Open Folder…")) { model.app?.openFolder(nil) }
                Button(L("New Workspace…")) { model.app?.newWorkspace(nil) }
                Button(L("Clone Repository…")) { model.app?.cloneFolder(nil) }
                Button(L("Research Setup…")) { model.app?.showResearch(space) }
                Divider()
                ForEach(model.visible.prefix(12)) { item in
                    Button(item.title) { model.open(path:item.root) }.help(item.root)
                }
            } label: { Image(systemName:"folder") }
            .fixedSize().help(L("Workspaces"))
            Button { model.app?.showGit(space) } label: {
                Label(gitLabel,systemImage:"arrow.triangle.branch").lineLimit(1).truncationMode(.middle)
            }.help(L("Source Control")).frame(maxWidth:115)
            Button { model.app?.settings(nil) } label: { Image(systemName:"gearshape") }.help(L("Settings"))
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

struct SetupPicker: View {
    @ObservedObject var model: Model
    @Binding var mode: String
    @Binding var provider: String
    var body: some View {
        Picker(L("How should mdview set up your research?"),selection:$mode) {
            Text(L("Standard research template")).tag("standard")
                .help(L("Keep a shared guide, handoffs, project goals, status, data and reports in one workspace."))
            if model.structure != model.builtin { Text(L("My saved structure")).tag("saved") }
            Text(L("Design in Plan mode")).tag("plan")
            Text(L("Design in Chat")).tag("chat")
        }.pickerStyle(.radioGroup)
            .onAppear {
                if model.structure != model.builtin { mode = "saved" }
                if !model.providerEnabled("codex") && model.providerEnabled("claude") { provider="claude" }
            }
        if ["plan","chat"].contains(mode) {
            Picker(L("Assistant"),selection:$provider) {
                Text("Codex").tag("codex")
                Text("Claude Code").tag("claude")
            }.pickerStyle(.segmented)
            Text(L("Start with a draft prompt. Review the proposed structure before creating files."))
                .font(.caption).foregroundStyle(.secondary)
        } else {
            Text(L("Preview shared guidance, project templates and Git exclusions before applying."))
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
                Section(L("Location")) {
                    if clone {
                        TextField(L("Repository URL"),text:$url,prompt:Text("https://github.com/owner/name.git"))
                            .onChange(of:url) { _, new in
                                if let tail = new.split(separator:"/").last {
                                    name = String(tail).replacingOccurrences(of:"\\.git$",with:"",options:.regularExpression)
                                }
                            }
                    }
                    TextField(L("Folder name"),text:$name,prompt:Text(L("My Research")))
                        .onChange(of:name) { old, _ in
                            if github && repo == GitHubName.suggest(old) { repo = GitHubName.suggest(name) }
                        }
                    LabeledContent(L("Location")) {
                        Text((parent as NSString).abbreviatingWithTildeInPath).lineLimit(1).truncationMode(.middle)
                        Button(L("Browse…")) { if let folder = model.chooseFolder("Choose") { parent = folder } }
                    }
                }
                if clone {
                    Section {
                        Text(L("Clones open with AI and repository commands disabled until you trust the folder."))
                        Button(L("Git & GitHub Settings…")) { model.app?.showSettings(section:"Git & GitHub") }
                    }
                } else {
                    Section {
                        Picker(L("Workspace type"),selection:$research) {
                            Text(L("General")).tag(false)
                            Text(L("Research")).tag(true)
                        }.pickerStyle(.segmented)
                        if research { SetupPicker(model:model,mode:$mode,provider:$provider) }
                        else { Text(L("An empty folder. Add a research structure at any time.")).foregroundStyle(.secondary) }
                    }
                    Section(L("Version Control")) {
                        Toggle(L("Initialize a Git repository"),isOn:$git).onChange(of:git) { _, enabled in if !enabled { github=false } }
                        Toggle(L("Create a private GitHub repository"),isOn:$github).onChange(of:github) { _, enabled in
                            if enabled { git = true; repo = GitHubName.suggest(name) }
                        }
                        if github {
                            TextField(L("Repository name"),text:$repo)
                            if !GitHubName.valid(repo) { Text(GitHubName.help).foregroundStyle(.orange) }
                        }
                    }
                }
            }.formStyle(.grouped)
            HStack {
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                Button(L("Cancel")) { model.app?.panels["create"]?.close() }.keyboardShortcut(.cancelAction)
                Button(L(clone ? "Clone" : "Create")) { start() }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(name.isEmpty || (clone && url.isEmpty) || (github && !GitHubName.valid(repo)))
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
        if github && !model.confirm("Create a private GitHub repository?", L("Create {0} in the connected GitHub account? No files will be pushed.",repo), "Create") { return }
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
            if let setupError { throw Failure(L("Your folder was created. Git setup needs attention.")+"\n"+L(setupError.localizedDescription)) }
        }
    }
}
