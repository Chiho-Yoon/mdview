import SwiftUI
import AppKit

enum SetupStep: Int, CaseIterable {
    case language, assistants, folder, template, history

    static func startup(language:String, complete:Bool) -> SetupStep? {
        if !["en","ko"].contains(language) { return .language }
        return complete ? nil : .assistants
    }

    @MainActor var title:String {
        switch self {
        case .language: return "English · 한국어"
        case .assistants: return L("Connect your assistants")
        case .folder: return L("Choose a workspace")
        case .template: return L("Choose a starting point")
        case .history: return L("Keep track of changes")
        }
    }

    var icon:String {
        switch self {
        case .language: return "globe"
        case .assistants: return "bubble.left.and.bubble.right"
        case .folder: return "folder"
        case .template: return "rectangle.3.group"
        case .history: return "clock.arrow.circlepath"
        }
    }
}

enum WorkspaceKind: String, CaseIterable {
    case empty, standard, design
    @MainActor var title:String {
        switch self {
        case .empty: return L("Empty")
        case .standard: return L("Standard research template")
        case .design: return L("Design your own research template")
        }
    }
    @MainActor var detail:String {
        switch self {
        case .empty: return L("Good for notes or a folder you already use. Keep your own layout and add a template later.")
        case .standard: return L("Start with a README that explains the folders, shared guidelines and how to pick up your work in a new chat. Preview before applying.")
        case .design: return L("Choose how you usually work. Claude or Codex will help you design a template to reuse across projects.")
        }
    }
    var icon:String { self == .empty ? "folder" : self == .standard ? "books.vertical" : "wand.and.stars" }
}

enum GitHubName {
    static func suggest(_ name:String) -> String {
        let slug = name.replacingOccurrences(of:"[^A-Za-z0-9_.-]+",with:"-",options:.regularExpression)
            .trimmingCharacters(in:CharacterSet(charactersIn:".-"))
        return slug.isEmpty ? "my-workspace" : String(slug.prefix(100))
    }

    static func valid(_ name:String) -> Bool {
        name.range(of:"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}\\z",options:.regularExpression) != nil
    }

    @MainActor static var help:String {
        L("Use up to 100 English letters, digits, dots, underscores or hyphens. Start with a letter, digit or underscore.")
    }
}

struct SetupDraft {
    var step:SetupStep
    var existing = false
    var name = ""
    var parent = FileManager.default.urls(for:.documentDirectory,in:.userDomainMask).first!.path
    var folder = ""
    var kind: WorkspaceKind = .standard
    var git = false
    var github = false
    var repo = ""
    var destination:String {
        existing ? folder : URL(fileURLWithPath:parent).appendingPathComponent(name).path
    }
    var hasFolder:Bool { existing ? !folder.isEmpty : !name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty }
    var suggestedRepo:String { GitHubName.suggest(name) }
    var validRepo:Bool { GitHubName.valid(repo) }
    var canContinue: Bool {
        switch step {
        case .folder: return hasFolder
        case .history: return hasFolder && (!github || (git && !existing && validRepo))
        default: return true
        }
    }

    mutating func back() {
        if let previous = SetupStep(rawValue:step.rawValue-1) { step=previous }
    }

    mutating func advance() {
        guard canContinue, let next = SetupStep(rawValue:step.rawValue+1) else { return }
        step = next
    }

    @MainActor
    func checkFolder() async throws {
        if existing {
            guard FileManager.default.isReadableFile(atPath:folder) else { throw Failure("Choose a readable folder.") }
        } else {
            _ = try await Backend.call("checkFolder", ["parent":parent,"name":name])
        }
    }

    /// Opening a pre-existing folder never implicitly grants trust or initializes Git.
    @MainActor
    func create() async throws -> Workspace {
        guard step == .history, canContinue else { throw Failure("Choose a folder first.") }
        let response = try await Backend.call(existing ? "open":"new",existing ? ["path":folder] : ["parent":parent,"name":name])
        guard let item = Workspace(response) else { throw Failure("Workspace creation failed.") }
        return item
    }

    @MainActor
    func configureGit(_ item:Workspace) async throws {
        guard git && !existing else { return }
        _ = try await Backend.call("git",["id":item.id,"action":"init"])
        if github {
            _ = try await Backend.call("git",["id":item.id,"action":"github","name":repo])
        }
    }
}

struct SetupWizard:View {
    @ObservedObject var model:Model
    @State var draft:SetupDraft
    @State private var waiting = false
    @State private var error = ""

    var body:some View {
        VStack(spacing:0) {
            if draft.step == .language {
                languageChoice
            } else {
                HStack(spacing:8) {
                    ForEach(SetupStep.allCases,id:\.self) { step in
                        Capsule().fill(step.rawValue <= draft.step.rawValue ? Color.accentColor : Color.secondary.opacity(0.18))
                            .frame(height:4)
                    }
                    Text("\(draft.step.rawValue + 1) / \(SetupStep.allCases.count)")
                        .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                }.padding(.horizontal,32).padding(.top,22)
                HStack(spacing:10) {
                    Image(systemName:draft.step.icon).foregroundStyle(Color.accentColor)
                    Text(draft.step.title)
                    Spacer()
                }.font(.title.bold()).padding(.horizontal,32).padding(.vertical,18)
                ScrollView {
                    VStack(alignment:.leading,spacing:16) {
                        switch draft.step {
                        case .assistants: assistants
                        case .folder: folder
                        case .template: template
                        case .history: history
                        case .language: EmptyView()
                        }
                    }.frame(maxWidth:.infinity,alignment:.leading).padding(.horizontal,32).padding(.bottom,12)
                }
            }
            if !error.isEmpty {
                Label(error,systemImage:"exclamationmark.circle").foregroundStyle(.orange).textSelection(.enabled)
                    .fixedSize(horizontal:false,vertical:true).padding(.horizontal,28).padding(.vertical,6)
            }
            if draft.step != .language {
                Divider()
                HStack(spacing:12) {
                    Button(L("Back")) { error=""; draft.back() }
                    if draft.step == .assistants {
                        Button(L("I know the basics. Go to Welcome")) { finishAtHome() }
                            .buttonStyle(.link)
                    }
                    Spacer()
                    if waiting { ProgressView().controlSize(.small) }
                    Button(nextTitle) { next() }.buttonStyle(.borderedProminent)
                        .keyboardShortcut(.defaultAction).disabled(!draft.canContinue || (draft.step == .history && draft.github && !model.providerEnabled("gh")))
                }.padding(.horizontal,28).padding(.vertical,17)
            }
        }.disabled(waiting)
        .task(id:draft.step) {
            if draft.step == .assistants { model.checkAccounts(["claude","codex"]) }
            if draft.step == .history { model.checkAccounts(["gh"]) }
        }
        .onReceive(NotificationCenter.default.publisher(for:NSApplication.didBecomeActiveNotification)) { _ in
            if draft.step == .history && !model.installed("git") { model.run { try await model.refresh() } }
        }
    }

    var languageChoice:some View {
        VStack(spacing:16) {
            Spacer()
            AppLogo(size:104)
            Text("mdview").font(.system(size:32,weight:.bold))
            VStack(spacing:4) {
                Text("Choose your language").font(.title2.weight(.medium))
                Text("사용할 언어를 선택하세요").font(.title3)
            }
            HStack(spacing:14) {
                ForEach(["en","ko"],id:\.self) { code in
                    Button { selectLanguage(code) } label: {
                        Text(code == "ko" ? "한국어" : "English").font(.title3.weight(.medium)).frame(width:146,height:36)
                    }.controlSize(.large)
                }
            }.padding(.vertical,10)
            if waiting { ProgressView().controlSize(.small) }
            Text("Change this later in Settings.  ·  설정에서 언제든지 변경할 수 있어요.")
                .font(.callout).foregroundStyle(.secondary)
            Spacer()
        }.frame(maxWidth:.infinity,maxHeight:.infinity)
    }

    @ViewBuilder var assistants:some View {
        Text(L("Choose one or both. You can use an existing sign-in or sign in with your own account. mdview will ask before installing any tools."))
            .fixedSize(horizontal:false,vertical:true)
        ForEach(["claude","codex"],id:\.self) { tool in
            AccountCard(model:model,tool:tool)
        }
        guidance("lock.shield",L("What gets shared?"),
            L("When you send a message, your assistant may receive attachments and files it reads with your permission. You can set this up later and work with documents offline."))
        Text(L("New to working with AI? Continue and we’ll set up a folder that helps you pick up where you left off."))
            .foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
    }

    @ViewBuilder var folder:some View {
        Text(L("A workspace is a folder on your Mac for one area of work. Keep related documents together. mdview keeps the chats for each workspace separate."))
            .fixedSize(horizontal:false,vertical:true)
        guidance("lightbulb",L("Give the next chat a starting point"),
            L("A new chat may not know what you decided yesterday. Write your goal, a decision and the next step in a note. Ask the assistant to read it when you return. This is context engineering."))
        Picker(L("Folder"),selection:$draft.existing) {
            Text(L("Create a new folder")).tag(false)
            Text(L("Use an existing folder")).tag(true)
        }.pickerStyle(.segmented).labelsHidden().onChange(of:draft.existing) { _,_ in
            error=""; draft.git=false; draft.github=false
        }
        if !draft.existing {
            TextField(L("Folder name"),text:$draft.name,prompt:Text(L("My Research")))
                .textFieldStyle(.roundedBorder).controlSize(.large)
                .onChange(of:draft.name) { old, _ in
                    if draft.repo == GitHubName.suggest(old) { draft.repo = draft.suggestedRepo }
                    error = ""
                }
        }
        HStack {
            VStack(alignment:.leading,spacing:4) {
                Text(draft.existing ? L("Selected folder") : L("New folder location")).font(.headline)
                Text(draft.destination.isEmpty ? L("Choose a folder to continue.") :
                    (draft.destination as NSString).abbreviatingWithTildeInPath)
                    .lineLimit(2).truncationMode(.middle).textSelection(.enabled).foregroundStyle(.secondary)
            }
            Spacer()
            Button(L("Browse…")) {
                if let folder = model.chooseFolder("Choose") {
                    if draft.existing { draft.folder=folder } else { draft.parent=folder }
                    error=""
                }
            }
        }
        Text(L("Nothing changes on disk until you finish setup. Existing files are kept."))
            .font(.callout).foregroundStyle(.secondary)
    }

    @ViewBuilder var template:some View {
        Text(L("A template gives new projects a familiar set of folders and notes. Choose what fits today."))
        ForEach(WorkspaceKind.allCases,id:\.self) { kind in
            let selected = kind == draft.kind
            Button { draft.kind=kind } label: {
                HStack(spacing:16) {
                    Image(systemName:kind.icon).font(.title2).frame(width:28).foregroundStyle(Color.accentColor)
                    VStack(alignment:.leading,spacing:5) {
                        Text(kind.title).font(.headline)
                        Text(kind.detail).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                    }.frame(maxWidth:.infinity,alignment:.leading)
                    Image(systemName:selected ? "checkmark.circle.fill" : "circle")
                        .font(.title2).foregroundStyle(selected ? Color.accentColor : Color.secondary)
                }.padding(16).background(selected ? Color.accentColor.opacity(0.09) : Color(nsColor:.controlBackgroundColor),in:RoundedRectangle(cornerRadius:12))
                    .overlay(RoundedRectangle(cornerRadius:12).stroke(selected ? Color.accentColor : .secondary.opacity(0.2),lineWidth:selected ? 1.6:1))
                    .contentShape(Rectangle())
            }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
        }
    }

    @ViewBuilder var history:some View {
        Text(L("Version history is essential for reliable context. A Git commit records a set of changes on this Mac so you can see what changed and why."))
            .fixedSize(horizontal:false,vertical:true)
        guidance("clock.arrow.circlepath",L("We strongly recommend connecting GitHub"),
            L("A private GitHub repository can keep a second copy of commits you push. Connecting an account does not upload files. Review what you share each time you push."))
        AccountCard(model:model,tool:"gh")
        if !model.installed("git") {
            HStack {
                Text(model.statuses["git"] ?? L("Install Git to keep version history on this Mac."))
                Spacer()
                Button(L("Install Git…")) { model.tool("git",action:"install") }
                Button(L("Check Again")) { model.run { try await model.refresh() } }
            }
        }
        if draft.existing {
            Text(L("Your folder stays as it is. Once you trust the folder, open Git in its title bar to check or initialize a repository."))
                .fixedSize(horizontal:false,vertical:true)
        } else if model.installed("git") {
            Toggle(L("Initialize local Git history for this folder"),isOn:$draft.git)
                .onChange(of:draft.git) { _, enabled in if !enabled { draft.github=false } }
            if model.providerEnabled("gh") {
                Toggle(L("Create an empty private GitHub repository"),isOn:$draft.github)
                    .onChange(of:draft.github) { _, enabled in
                        if enabled {
                            draft.git=true
                            if draft.repo.isEmpty { draft.repo=draft.suggestedRepo }
                        }
                    }
                if draft.github {
                    TextField(L("Repository name"),text:$draft.repo).textFieldStyle(.roundedBorder)
                    if !draft.validRepo {
                        Text(GitHubName.help)
                            .font(.callout).foregroundStyle(.orange).fixedSize(horizontal:false,vertical:true)
                    }
                }
            }
        }
        Text(L("You can finish without GitHub and connect later in Settings.")).foregroundStyle(.secondary)
        Label((draft.destination as NSString).abbreviatingWithTildeInPath,systemImage:"folder").lineLimit(1)
            .truncationMode(.middle).font(.callout)
            .onChange(of:model.providerEnabled("gh")) { _,on in if !on { draft.github=false } }
    }

    func guidance(_ icon:String,_ title:String,_ body:String) -> some View {
        HStack(alignment:.top,spacing:12) {
            Image(systemName:icon).font(.title3).foregroundStyle(Color.accentColor)
            VStack(alignment:.leading,spacing:6) {
                Text(title).font(.headline)
                Text(body).fixedSize(horizontal:false,vertical:true)
            }.frame(maxWidth:.infinity,alignment:.leading)
        }.padding(14).background(Color.accentColor.opacity(0.08),in:RoundedRectangle(cornerRadius:12))
    }

    var nextTitle:String {
        switch draft.step {
        case .assistants: return L("Guide Me")
        case .history:
            if draft.kind == .design { return L("Finish & Design") }
            return draft.kind == .standard ? L("Finish & Preview") : L("Finish & Open")
        default: return L("Continue")
        }
    }

    func selectLanguage(_ code:String) {
        perform {
            try await model.chooseLanguage(code)
            draft.advance()
        }
    }

    func finishAtHome() {
        perform {
            try await model.completeSetup()
            model.app?.panels["wizard"]?.close()
            model.app?.welcome(nil)
        }
    }

    func perform(_ operation:@escaping @MainActor () async throws -> Void) {
        guard !waiting else { return }
        waiting=true; error=""
        Task {
            defer { waiting=false }
            do { try await operation() }
            catch { self.error = L(error.localizedDescription) }
        }
    }

    func next() {
        guard draft.canContinue else { return }
        if draft.step != .history {
            perform {
                if draft.step == .folder { try await draft.checkFolder() }
                draft.advance()
            }
            return
        }
        if draft.github {
            guard model.providerEnabled("gh"), model.confirm("Create a private GitHub repository?",
                L("Create {0} in the connected GitHub account? No files will be pushed.",draft.repo),"Create") else { return }
        }
        perform {
            let item = try await draft.create()
            var issues = [String]()
            do { try await draft.configureGit(item) } catch {
                issues.append(L("Your folder was created. Git setup needs attention.")+"\n"+L(error.localizedDescription))
            }
            do {
                try await model.completeSetup()
                try await model.refresh()
            } catch { issues.append(L(error.localizedDescription)) }
            if draft.kind != .design { model.app?.panels["wizard"]?.close() }
            switch draft.kind {
            case .empty: model.app?.open(item,chat:"/__mdview/chats?welcome=empty")
            case .standard:
                model.app?.open(item)
                model.app?.showLayout(item,draft:model.builtin,useDefault:false)
            case .design: model.app?.interview(item,continuingWizard:true)
            }
            if !issues.isEmpty { model.report(Failure(issues.joined(separator:"\n"))) }
        }
    }
}
