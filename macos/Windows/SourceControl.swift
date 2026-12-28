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

    var body: some View {
        VStack(alignment:.leading,spacing:12) {
            HStack {
                Text(space.title).font(.title2.weight(.semibold)).lineLimit(1)
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                if trusted {
                    Button("Git & GitHub…") { model.app?.showSettings(section:"Git & GitHub") }
                    Button("Refresh") { load() }
                }
            }
            if !trusted {
                Spacer()
                Text("Trust this folder to run Git commands. Repository settings and hooks can execute code.").foregroundStyle(.secondary)
                Button("Trust Folder…") {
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
                        Text(path.isEmpty ? "Diff" : path).font(.headline).lineLimit(1).truncationMode(.middle)
                        ScrollView([.vertical,.horizontal]) {
                            Text(details.isEmpty ? "Choose a file to view changes." : details)
                                .font(.system(.caption,design:.monospaced)).textSelection(.enabled).padding(12)
                        }.frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.topLeading)
                            .background(Color(nsColor:.textBackgroundColor)).clipShape(RoundedRectangle(cornerRadius:8))
                    }.padding(.leading,10)
                }
                Divider()
                HStack {
                    TextField("Commit message",text:$message).textFieldStyle(.roundedBorder)
                    Button("Commit Selected (\(selected.count))") { reviewCommit() }
                        .buttonStyle(.borderedProminent).disabled(selected.isEmpty || message.isEmpty)
                }
            } else {
                Spacer()
                if info["repository"] as? Bool == false {
                    Text("This folder has no Git repository.").foregroundStyle(.secondary)
                    Button("Initialize Git Repository") { execute("init") }.buttonStyle(.borderedProminent)
                }
                Spacer()
            }
            if !feedback.isEmpty { Text(feedback).textSelection(.enabled).lineLimit(4).foregroundStyle(.secondary) }
        }.padding(20).disabled(busy)
        .task(id:trusted) { if trusted { load() } }
        .sheet(isPresented:$showReview) {
            VStack(alignment:.leading,spacing:15) {
                Text(review == "push" ? "Review outgoing commits" : "Review selected files").font(.title2.bold())
                ScrollView { Text(reviewBody).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled) }
                HStack {
                    Spacer()
                    Button("Cancel") { showReview = false }.keyboardShortcut(.cancelAction)
                    Button(review=="push" ? "Push Commits" : "Commit Locally") {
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
                        if model.confirm("Switch to \(ref)?","Switching branches can change open files. Save any edits first.","Switch") {
                            execute("switch",["branch":ref])
                        }
                    }.disabled(ref == active)
                }
            } label: { Label(active.isEmpty ? "Detached HEAD" : active,systemImage:"arrow.triangle.branch") }.frame(maxWidth:160)
            let remote = info["remote"] as? String ?? ""
            Text(remote.isEmpty ? "No remote" : remote).lineLimit(1).truncationMode(.middle).help(remote)
            Spacer()
            Button(editing ? "Done" : "Configure") { editing.toggle() }
            Button("Fetch") { execute("fetch") }.disabled(remote.isEmpty)
            Button("Pull") {
                if model.confirm("Pull from origin?", "Only fast-forward updates are allowed. Save open files first.","Pull") { execute("pull") }
            }.disabled(remote.isEmpty)
            Button("Push…") { reviewPush() }.disabled(remote.isEmpty)
        }
    }

    var configuration: some View {
        VStack {
            HStack {
                TextField("Author name",text:$author)
                TextField("Author email",text:$email)
                Button("Save Local Identity") { execute("identity",["name":author,"email":email]) }
            }
            HStack {
                TextField("New branch name",text:$branch)
                Button("Create and Switch") { execute("branch",["branch":branch]) }.disabled(branch.isEmpty)
            }
            HStack {
                TextField("Origin URL (HTTPS or SSH)",text:$url)
                Button("Set Origin…") {
                    if model.confirm("Set origin?",url,"Set Origin") { execute("remote",["url":url]) }
                }.disabled(url.isEmpty)
            }
            if (info["remote"] as? String ?? "").isEmpty {
                HStack {
                    TextField("GitHub repository name",text:$repo)
                    Button("Create Private GitHub Repository…") {
                        if model.confirm("Create \(repo) on GitHub?", "This creates a private repository under the connected account. Files are pushed separately.","Create") {
                            execute("github",["name":repo])
                        }
                    }.disabled(repo.isEmpty)
                }
            }
        }.textFieldStyle(.roundedBorder)
    }

    var fileList: some View {
        VStack(alignment:.leading) {
            Text("Changes (\(changes.count))").font(.headline)
            ScrollView {
                LazyVStack(alignment:.leading,spacing:9) {
                    ForEach(changes.indices,id:\.self) { index in
                        let item = changes[index]
                        let file = item["path"] as? String ?? ""
                        let reason = item["blocked"] as? String ?? ""
                        let warning = item["warning"] as? String ?? ""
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
                if changes.isEmpty { Text("Working tree clean").foregroundStyle(.secondary) }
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
            if repo.isEmpty { repo=space.title.replacingOccurrences(of:" ",with:"-") }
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
            let note = [item?["blocked"],item?["warning"]].compactMap{$0 as? String}.filter{!$0.isEmpty}.joined(separator:"\n")
            details=(note.isEmpty ? "" : note+"\n\n") + (result["text"] as? String ?? "")
        }
    }
    func reviewCommit() {
        run("review",["paths":selected.sorted()]) { data in
            let items = data["items"] as? [JSON] ?? []
            reviewBody=message+"\n\n"+items.map { item -> String in
                let warning = item["warning"] as? String ?? ""
                return (item["path"] as? String ?? "") + (warning.isEmpty ? "" : "\n⚠ " + warning + "\n")
            }.joined(separator:"\n")
            ticket=data["ticket"] as? String ?? ""
            review="commit"; showReview=true
        }
    }
    func reviewPush() {
        run("outgoing") { data in
            guard let commits=data["commits"] as? [String],!commits.isEmpty else { feedback="Already up to date."; return }
            reviewBody = (data["url"] as? String ?? "") + "\nBranch  " + (data["branch"] as? String ?? "")
                + "\n\nAll \(commits.count) commits below will be shared, including earlier work.\n\n" + commits.joined(separator:"\n\n")
            ticket=data["ticket"] as? String ?? ""
            review="push"; showReview=true
        }
    }
}
