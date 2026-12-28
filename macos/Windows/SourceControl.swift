import SwiftUI
import AppKit

struct SourceControl: View {
    @ObservedObject var model: Model
    let space: Workspace
    @State private var info: JSON = [:]
    @State private var busy = false
    @State private var author = ""
    @State private var email = ""
    @State private var url = ""
    @State private var branch = ""
    @State private var repo = ""
    @State private var message = ""
    @State private var selected: Set<String> = []
    @State private var path = ""
    @State private var details = ""
    @State private var feedback = ""
    @State private var review = ""
    @State private var ticket = ""
    @State private var reviewBody = ""
    @State private var showReview = false
    @State private var editing = false
    var changes: [JSON] { info["changes"] as? [JSON] ?? [] }
    var trusted: Bool { model.latest(space).trusted }

    func warningText(_ item:JSON) -> String {
        (item["warning"] as? String ?? "").components(separatedBy:", ").map { L($0) }.joined(separator:", ")
    }

    var body: some View {
        VStack(alignment:.leading,spacing:12) {
            HStack {
                Text(space.title).font(.title2.weight(.semibold)).lineLimit(1)
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                if trusted {
                    Button(L("Git & GitHub…")) { model.app?.showSettings(section:"Git & GitHub") }
                    Button(L("Refresh")) { load() }
                }
            }
            if !trusted {
                Spacer()
                Text(L("Trust this folder to run Git commands. Repository settings and hooks can execute code.")).foregroundStyle(.secondary)
                Button(L("Trust Folder…")) {
                    model.run { _ = try await model.setTrust(space,enabled:true) }
                }
                Spacer()
            } else if info["repository"] as? Bool == true {
                header
                if editing { configuration }
                Divider()
                HSplitView {
                    fileList.frame(minWidth:220,idealWidth:305,maxWidth:420).padding(.trailing,10)
                    VStack(alignment:.leading) {
                        Text(path.isEmpty ? L("Diff") : path).font(.headline).lineLimit(1).truncationMode(.middle)
                        ScrollView([.vertical,.horizontal]) {
                            Text(details.isEmpty ? L("Choose a file to view changes.") : details)
                                .font(.system(.caption,design:.monospaced)).textSelection(.enabled).padding(12)
                        }.frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.topLeading)
                            .background(Color(nsColor:.textBackgroundColor)).clipShape(RoundedRectangle(cornerRadius:8))
                    }.padding(.leading,10)
                }
                Divider()
                HStack {
                    TextField(L("Commit message"),text:$message).textFieldStyle(.roundedBorder)
                    Button(L("Commit Selected ({0})",String(selected.count))) { reviewCommit() }
                        .buttonStyle(.borderedProminent).disabled(selected.isEmpty || message.isEmpty)
                }
            } else {
                Spacer()
                if info["repository"] as? Bool == false {
                    Text(L("This folder has no Git repository.")).foregroundStyle(.secondary)
                    Button(L("Initialize Git Repository")) { execute("init") }.buttonStyle(.borderedProminent)
                }
                Spacer()
            }
            if !feedback.isEmpty { Text(L(feedback)).textSelection(.enabled).lineLimit(4).foregroundStyle(.secondary) }
        }.padding(20).disabled(busy)
        .task(id:trusted) { if trusted { load() } }
        .sheet(isPresented:$showReview) {
            VStack(alignment:.leading,spacing:15) {
                Text(L(review == "push" ? "Review outgoing commits" : "Review selected files")).font(.title2.bold())
                ScrollView { Text(reviewBody).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled) }
                HStack {
                    Spacer()
                    Button(L("Cancel")) { showReview = false }.keyboardShortcut(.cancelAction)
                    Button(L(review=="push" ? "Push Commits" : "Commit Locally")) {
                        showReview = false
                        execute(review,["ticket":ticket,"paths":selected.sorted(),"message":message])
                    }.buttonStyle(.borderedProminent)
                }
            }.padding(22).frame(width:565,height:395)
        }
    }

    var header: some View {
        HStack {
            let active = info["branch"] as? String ?? ""
            Menu {
                ForEach(info["branches"] as? [String] ?? [],id:\.self) { ref in
                    Button(ref) {
                        if model.confirm(L("Switch to {0}?",ref),"Switching branches can change open files. Save any edits first.","Switch") {
                            execute("switch",["branch":ref])
                        }
                    }.disabled(ref == active)
                }
            } label: { Label(active.isEmpty ? L("Detached HEAD") : active,systemImage:"arrow.triangle.branch") }.frame(maxWidth:160)
            let remote = info["remote"] as? String ?? ""
            Text(remote.isEmpty ? L("No remote") : remote).lineLimit(1).truncationMode(.middle).help(remote)
            Spacer()
            Button(L(editing ? "Done" : "Configure")) { editing.toggle() }
            Button(L("Fetch")) { execute("fetch") }.disabled(remote.isEmpty)
            Button(L("Pull")) {
                if model.confirm("Pull from origin?", "Only fast-forward updates are allowed. Save open files first.","Pull") { execute("pull") }
            }.disabled(remote.isEmpty)
            Button(L("Push…")) { reviewPush() }.disabled(remote.isEmpty)
        }
    }

    var configuration: some View {
        VStack {
            HStack {
                TextField(L("Author name"),text:$author)
                TextField(L("Author email"),text:$email)
                Button(L("Save Local Identity")) { execute("identity",["name":author,"email":email]) }
            }
            HStack {
                TextField(L("New branch name"),text:$branch)
                Button(L("Create and Switch")) { execute("branch",["branch":branch]) }.disabled(branch.isEmpty)
            }
            HStack {
                TextField(L("Origin URL (HTTPS or SSH)"),text:$url)
                Button(L("Set Origin…")) {
                    if model.confirm("Set origin?",url,"Set Origin") { execute("remote",["url":url]) }
                }.disabled(url.isEmpty)
            }
            if (info["remote"] as? String ?? "").isEmpty {
                HStack {
                    TextField(L("GitHub repository name"),text:$repo)
                    Button(L("Create Private GitHub Repository…")) {
                        if model.confirm(L("Create {0} on GitHub?",repo), "This creates a private repository under the connected account. Files are pushed separately.","Create") {
                            execute("github",["name":repo])
                        }
                    }.disabled(!GitHubName.valid(repo))
                }
                if !GitHubName.valid(repo) { Text(GitHubName.help).foregroundStyle(.orange) }
            }
        }.textFieldStyle(.roundedBorder)
    }

    var fileList: some View {
        VStack(alignment:.leading) {
            Text(L("Changes ({0})",String(changes.count))).font(.headline)
            ScrollView {
                LazyVStack(alignment:.leading,spacing:9) {
                    ForEach(changes.indices,id:\.self) { index in
                        let item = changes[index]
                        let file = item["path"] as? String ?? ""
                        let reason = L(item["blocked"] as? String ?? "")
                        let warning = warningText(item)
                        HStack {
                            Toggle("",isOn:Binding(get:{selected.contains(file)},set:{ enabled in
                                if enabled { selected.insert(file) } else { selected.remove(file) }
                            })).labelsHidden().disabled(!reason.isEmpty).help(reason)
                            Text(item["code"] as? String ?? "").font(.system(.caption,design:.monospaced))
                            Button(file) { showDiff(file) }.buttonStyle(.link).lineLimit(1).truncationMode(.middle).help(file)
                            if !warning.isEmpty || !reason.isEmpty {
                                Image(systemName:"exclamationmark.triangle.fill").foregroundStyle(.orange).help(reason+warning)
                            }
                        }
                    }
                }
                if changes.isEmpty { Text(L("Working tree clean")).foregroundStyle(.secondary) }
            }
        }
    }

    func run(_ action:String, _ args:JSON = [:], success:@escaping @MainActor (JSON)->Void) {
        guard trusted, !busy else { return }
        busy=true; feedback=""
        Task {
            defer { busy=false }
            do {
                var fields=args
                fields["action"]=action; fields["id"]=space.id
                success(try await Backend.call("git",fields))
            } catch { feedback=error.localizedDescription }
        }
    }
    func load() { execute("status") }
    func execute(_ action:String,_ args:JSON = [:]) {
        run(action,args) { data in
            info=data
            author=data["author"] as? String ?? ""
            email=data["email"] as? String ?? ""
            url=data["remote"] as? String ?? ""
            if repo.isEmpty { repo=GitHubName.suggest(space.title) }
            selected.removeAll(); details=""; path=""
            if action=="commit" { message=""; feedback="Committed locally. Review outgoing commits before pushing." }
            else if action=="push" { feedback="Pushed the reviewed commits." }
            else if action=="github" { feedback="Private repository created. No files have been pushed." }
            if action=="init" { editing=true }
            if ["pull","branch","switch"].contains(action) { model.app?.refreshFiles(space) }
        }
    }
    func showDiff(_ file:String) {
        run("diff",["path":file]) { result in
            path=file
            let item = changes.first { $0["path"] as? String == file }
            let note = [L(item?["blocked"] as? String ?? ""),warningText(item ?? [:])].filter{!$0.isEmpty}.joined(separator:"\n")
            details=(note.isEmpty ? "" : note+"\n\n") + (result["text"] as? String ?? "")
        }
    }
    func reviewCommit() {
        run("review",["paths":selected.sorted()]) { data in
            let items = data["items"] as? [JSON] ?? []
            reviewBody=message+"\n\n"+items.map { item -> String in
                let warning = warningText(item)
                return (item["path"] as? String ?? "") + (warning.isEmpty ? "" : "\n⚠ " + warning + "\n")
            }.joined(separator:"\n")
            ticket=data["ticket"] as? String ?? ""
            review="commit"; showReview=true
        }
    }
    func reviewPush() {
        run("outgoing") { data in
            guard let commits=data["commits"] as? [String],!commits.isEmpty else { feedback="Already up to date."; return }
            reviewBody = (data["url"] as? String ?? "") + "\n" + L("Branch") + "  " + (data["branch"] as? String ?? "")
                + "\n\n" + L("All {0} commits below will be shared, including earlier work.",String(commits.count)) + "\n\n" + commits.joined(separator:"\n\n")
            ticket=data["ticket"] as? String ?? ""
            review="push"; showReview=true
        }
    }
}
