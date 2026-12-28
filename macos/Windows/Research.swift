import SwiftUI
import AppKit
import WebKit

@MainActor
struct DesignSource {
    let space:Workspace
    let sid:String
    weak var view:WKWebView?

    func currentWindow() async -> NSWindow? {
        guard let view, let window = view.window else { return nil }
        let active = try? await view.evaluateJavaScript("""
            (document.getElementById('chat-frame')?.contentWindow || window).mdviewDesignID || ''
            """) as? String
        return active == sid ? window : nil
    }
}

struct ResearchSetup: View {
    @ObservedObject var model:Model
    let space:Workspace
    let candidate:JSON?
    @State private var mode = "standard"
    @State private var provider = "codex"

    var body:some View {
        VStack(alignment:.leading,spacing:14) {
            Text(L("Start a research workspace")).font(.title2.bold())
            Button(L("Template Interview…")) {
                model.app?.panels["research"]?.close()
                model.app?.interview(space)
            }.help(L("Design your template in Plan mode"))
            Form {
                if let candidate {
                    Button(L("Review the structure in this folder…")) {
                        model.app?.panels["research"]?.close()
                        model.app?.showLayout(space,draft:Backend.formatted(candidate),useDefault:false)
                    }
                }
                SetupPicker(model:model,mode:$mode,provider:$provider)
            }.formStyle(.grouped)
            HStack {
                Text(L("Existing documents stay in place.")).foregroundStyle(.secondary)
                Spacer()
                Button(L(["plan","chat"].contains(mode) ? "Open Setup Chat" : "Review Structure")) {
                    model.app?.panels["research"]?.close()
                    if ["plan","chat"].contains(mode) { model.assist(space,mode:mode,provider:provider) }
                    else { model.app?.showLayout(space,draft:mode=="standard" ? model.builtin : model.structure,useDefault:false) }
                }.buttonStyle(.borderedProminent)
            }
        }.padding(20)
    }
}

struct LayoutEditor: View {
    @ObservedObject var model: Model
    let space: Workspace?
    @State var text: String
    @State var saveAsDefault: Bool
    var design:DesignSource? = nil
    @State private var changes: [String] = []
    @State private var error = ""
    @State private var previewed = ""
    @State private var readme = ""
    @State private var busy = false
    @State private var useWorkspace = true
    @State private var rawEditor = false

    var summary: JSON {
        guard let data = text.data(using:.utf8) else { return [:] }
        return (try? JSONSerialization.jsonObject(with:data) as? JSON) ?? [:]
    }
    var extraFiles: [String:String] { summary["files"] as? [String:String] ?? [:] }
    var documents: [String] { ["PROJECT.md","STATUS.md","AGENTS.md","CLAUDE.md"] + extraFiles.keys.sorted() }
    var body: some View {
        VStack(alignment:.leading,spacing:12) {
            HStack {
                Text(L("Research structure")).font(.title2.bold())
                Spacer()
                Button(L("Load Saved")) { text = model.structure }
                Button(L("Restore Standard")) { text = model.builtin }
            }
            Text(L("Each project includes goals, progress and instructions for Codex and Claude. Edit the folders here or use JSON for extra document templates."))
                .foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            HSplitView {
                VStack {
                    Picker(L("Editor"),selection:$rawEditor) {
                        Text(L("Folders & Guidance")).tag(false)
                        Text("JSON").tag(true)
                    }.pickerStyle(.segmented).labelsHidden().padding([.horizontal,.top],10)
                    if rawEditor || summary.isEmpty {
                        TextEditor(text:$text).font(.system(.body,design:.monospaced)).disableAutocorrection(true)
                            .padding(8).background(.background)
                    } else { LayoutFields(text:$text) }
                }.frame(minWidth:320)
                ScrollView {
                    VStack(alignment:.leading,spacing:8) {
                        Text(L("Project template")).font(.headline)
                        Text((summary["projects"] as? String ?? "projects") + "/<name>/").font(.system(.body,design:.monospaced))
                        ForEach(Array((summary["folders"] as? [String] ?? []).enumerated()),id:\.offset) { _, item in
                            Label(item,systemImage:"folder")
                        }
                        ForEach(Array(documents.enumerated()), id:\.offset) { _, item in
                            if let contents = extraFiles[item] {
                                DisclosureGroup {
                                    Text(contents).textSelection(.enabled).font(.caption)
                                } label:{ Label(item,systemImage:"doc.text") }
                            } else { Label(item,systemImage:"doc.text") }
                        }
                        Text(L("Git ignores")).font(.headline)
                        Text((summary["private"] as? [String] ?? []).joined(separator:", ")).foregroundStyle(.secondary)
                        if useWorkspace && !changes.isEmpty {
                            Divider()
                            Text(L("Workspace preview")).font(.headline)
                            if !readme.isEmpty {
                                DisclosureGroup(L("Preview root README.md")) {
                                    Text(verbatim:readme).textSelection(.enabled)
                                        .font(.system(.caption,design:.monospaced))
                                        .fixedSize(horizontal:false,vertical:true)
                                }
                            }
                            ForEach(changes,id:\.self) { change in
                                Text(L(String(change.prefix(while:{$0 != " "}))) + String(change.drop(while:{$0 != " "}))).foregroundStyle(change.hasPrefix("Keep") ? Color.secondary : Color.primary)
                            }
                            Text(L("Existing files keep their contents. Edit existing templates and .gitignore directly to change their contents.")).font(.caption)
                        }
                    }.frame(maxWidth:.infinity,alignment:.leading).padding(10)
                }.frame(minWidth:245)
            }.background(Color(nsColor:.controlBackgroundColor)).clipShape(RoundedRectangle(cornerRadius:9))
            if let space {
                Toggle(L("Apply to {0} after preview",space.title),isOn:$useWorkspace)
                Toggle(L("Make this my default for new research workspaces"),isOn:$saveAsDefault)
            } else {
                Text(L("Changes to this default leave existing workspaces and projects untouched.")).foregroundStyle(.secondary)
            }
            if design != nil {
                Text(L("Applying or saving finishes this design and deletes its temporary chat.")).font(.callout).foregroundStyle(.secondary)
            }
            if !error.isEmpty {
                HStack {
                    Text(L(error)).foregroundStyle(.red).textSelection(.enabled)
                    if space != nil { Button(L("Refresh Preview"),action:preview) }
                }
            }
            HStack {
                Spacer()
                Button(L("Cancel")) { model.app?.panels["layout"]?.close() }.keyboardShortcut(.cancelAction)
                if space != nil && useWorkspace && previewed != text {
                    Button(L("Preview Changes"),action:preview).buttonStyle(.borderedProminent)
                } else {
                    Button(L(space != nil && useWorkspace ? "Apply Structure" : "Save Default"),action:apply)
                        .buttonStyle(.borderedProminent).disabled(space != nil && !useWorkspace && !saveAsDefault || text.isEmpty)
                }
            }
        }.padding(20).disabled(busy)
        .onChange(of:text) { _,_ in changes=[]; readme=""; previewed=""; error="" }
        .onChange(of:useWorkspace) { _,_ in error="" }
        .task { if space != nil { preview() } }
    }

    func preview() {
        guard let space else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                let result = try await Backend.call("preview",["id":space.id,"layout":text])
                changes = result["changes"] as? [String] ?? []
                readme = result["readme"] as? String ?? ""
                previewed = text
                error = ""
            } catch { self.error = error.localizedDescription }
        }
    }

    func apply() {
        busy = true
        Task {
            defer { busy = false }
            do {
                if let window = await design?.currentWindow(),
                   let app = model.app, !(await app.canDiscard([window])) { return }
                if let space, useWorkspace {
                    guard previewed == text else { return }
                    var fields:JSON = ["id":space.id,"layout":text,"expected":changes]
                    if let design { fields["designID"] = design.sid }
                    _ = try await Backend.call("apply",fields)
                }
                if saveAsDefault || space == nil {
                    var fields:JSON = ["layout":text]
                    if let design, space == nil || !useWorkspace {
                        fields["designID"] = design.sid
                        fields["id"] = design.space.id
                    }
                    _ = try await Backend.call("default",fields)
                }
                try await model.refresh()
                model.app?.panels["layout"]?.close()
                if let window = await design?.currentWindow() { window.close() }
                if let space {
                    if useWorkspace { await model.app?.researchReady(space) }
                    else if design != nil { model.app?.open(space,chat:"/__mdview/chats?welcome=empty") }
                }
            } catch { self.error=error.localizedDescription }
        }
    }
}

private struct LayoutFields: View {
    @Binding var text:String
    @State private var newFolder = ""
    var values: JSON {
        (try? JSONSerialization.jsonObject(with:Data(text.utf8)) as? JSON) ?? [:]
    }
    var folders: [String] { values["folders"] as? [String] ?? [] }
    var excluded: [String] { values["private"] as? [String] ?? [] }
    func update(_ changes:JSON) {
        text = Backend.formatted(values.merging(changes) { _,updated in updated })
    }
    func field(_ key:String) -> Binding<String> {
        Binding(get:{ values[key] as? String ?? "" },set:{ update([key:$0]) })
    }
    var body: some View {
        ScrollView {
            VStack(alignment:.leading,spacing:10) {
                Text(L("Projects folder")).font(.headline)
                TextField("projects",text:field("projects")).textFieldStyle(.roundedBorder)
                Divider()
                HStack {
                    Text(L("Folders per project")).font(.headline)
                    Spacer()
                    Text(L("Ignore in Git")).font(.caption).foregroundStyle(.secondary)
                }
                ForEach(Array(folders.enumerated()),id:\.offset) { _,name in
                    HStack {
                        Text(name).lineLimit(1).truncationMode(.middle)
                        Spacer()
                        Toggle(L("Ignore {0} in Git",name),isOn:Binding(get:{excluded.contains(name)},set:{ on in
                            update(["private":on ? excluded+[name] : excluded.filter{$0 != name}])
                        })).labelsHidden().help(L("Exclude from a new .gitignore"))
                        Button {
                            update(["folders":folders.filter{$0 != name},"private":excluded.filter{$0 != name}])
                        } label:{ Image(systemName:"minus.circle") }.buttonStyle(.plain).help(L("Remove from template"))
                    }
                }
                HStack {
                    TextField(L("Add a folder"),text:$newFolder).textFieldStyle(.roundedBorder).onSubmit { add() }
                    Button(L("Add"),action:add).disabled(!canAdd)
                }
                Divider()
                Text(L("Shared instructions")).font(.headline)
                TextEditor(text:field("instructions")).frame(minHeight:100).padding(6)
                    .background(Color(nsColor:.textBackgroundColor)).clipShape(RoundedRectangle(cornerRadius:6))
            }.padding(14)
        }
    }
    var candidate:String { newFolder.trimmingCharacters(in:.whitespacesAndNewlines) }
    var canAdd:Bool { !candidate.isEmpty && !folders.contains(where:{$0.lowercased()==candidate.lowercased()}) }
    func add() {
        guard canAdd else { return }
        update(["folders":folders+[candidate]])
        newFolder=""
    }
}
