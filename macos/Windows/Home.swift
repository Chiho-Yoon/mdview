import SwiftUI
import AppKit

struct Welcome:View {
    @ObservedObject var model:Model

    var body:some View {
        VStack(spacing:0) {
            HStack(spacing:0) {
                VStack(alignment:.leading,spacing:10) {
                    HStack(spacing:10) {
                        Image(nsImage:NSApp.applicationIconImage).resizable().frame(width:60,height:60)
                        VStack(alignment:.leading,spacing:3) {
                            Text("MDView").font(.system(size:26,weight:.bold))
                            Text(L("Your documents and AI, together.")).font(.callout).foregroundStyle(.secondary)
                        }
                    }.padding(.bottom,10)
                    Button { model.app?.startWizard(nil) } label: {
                        HStack {
                            Label(L("New Workspace Wizard…"),systemImage:"wand.and.stars").font(.headline)
                            Spacer()
                            Image(systemName:"chevron.right").font(.caption)
                        }.frame(maxWidth:.infinity).padding(.vertical,7).padding(.horizontal,4)
                    }.buttonStyle(.borderedProminent)
                    Text(L("First time? Get help choosing a folder, template and version history."))
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true).padding(.bottom,6)
                    action(L("Open Folder…"),"folder") { model.app?.openFolder(nil) }
                    action(L("New Workspace…"),"square.and.pencil") { model.app?.newWorkspace(nil) }
                    action(L("Clone Repository…"),"arrow.down.circle") { model.app?.cloneFolder(nil) }
                    Spacer(minLength:4)
                }.frame(width:298).padding(24)
                Divider()
                VStack(alignment:.leading,spacing:14) {
                    HStack {
                        Text(L("Recent Workspaces")).font(.title3.bold())
                        Spacer()
                        Button { model.app?.showSettings(section:"General") } label: { Image(systemName:"gearshape") }
                            .buttonStyle(.borderless).help(L("Settings"))
                    }
                    if model.visible.isEmpty {
                        VStack(alignment:.leading,spacing:10) {
                            Image(systemName:"folder.badge.plus").font(.title).foregroundStyle(.secondary)
                            Text(L("Your folders will appear here.")).font(.headline)
                            Text(L("Open a folder on this Mac to read and edit your documents. You can start without an account."))
                                .foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                        }.frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.leading)
                    } else {
                        ScrollView {
                            LazyVStack(alignment:.leading,spacing:5) {
                                ForEach(model.visible) { item in
                                    Button { model.open(path:item.root) } label: {
                                        HStack {
                                            Image(systemName:"folder.fill").font(.title2).foregroundStyle(Color.accentColor)
                                            VStack(alignment:.leading,spacing:3) {
                                                Text(item.title).fontWeight(.medium)
                                                Text((item.root as NSString).abbreviatingWithTildeInPath)
                                                    .font(.caption).foregroundStyle(.secondary).truncationMode(.middle)
                                            }.lineLimit(1)
                                            Spacer()
                                        }.contentShape(Rectangle()).padding(.vertical,7)
                                    }.buttonStyle(.plain).help(item.root)
                                        .contextMenu { Button(L("Remove from Recents")) { model.hideRecent(item) } }
                                }
                            }
                        }
                    }
                    Button(L("Manage Workspaces…")) { model.app?.showSettings(section:"Workspaces") }.buttonStyle(.link)
                }.padding(24).frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.topLeading)
                    .background(.quaternary.opacity(0.45))
            }.frame(minHeight:348)
            Divider()
            VStack(spacing:8) {
                HStack {
                    Text(L("AI accounts")).font(.headline)
                    Spacer()
                    Button(L("Account Settings…")) { model.app?.showSettings(section:"AI Assistants") }.buttonStyle(.link)
                }
                AccountCard(model:model,tool:"claude")
                AccountCard(model:model,tool:"codex")
            }.padding(.horizontal,24).padding(.vertical,16)
        }.onAppear { model.checkAccounts(["claude","codex"]) }
    }

    func action(_ label:String,_ icon:String,run:@escaping ()->Void) -> some View {
        Button(action:run) {
            HStack { Label(label,systemImage:icon); Spacer() }.frame(maxWidth:.infinity).padding(.vertical,4).padding(.horizontal,5)
        }
    }
}
