import SwiftUI
import AppKit

struct Interview: View {
    @ObservedObject var model:Model
    let space:Workspace
    @State var prompt = ""
    @State private var provider = "codex"
    @State private var copied = false

    var body:some View {
        VStack(alignment:.leading,spacing:14) {
            Label(L("Design your template in Plan mode"),systemImage:"wand.and.stars").font(.title.bold())
            Label(space.title,systemImage:"folder").foregroundStyle(.secondary)
            Text(L("Choose the assistant that will interview you. You only need one."))
            Picker(L("Assistant"),selection:$provider) {
                Text("Claude Code").tag("claude")
                Text("OpenAI Codex").tag("codex")
            }.pickerStyle(.segmented).labelsHidden()
            if !model.providerEnabled(provider) {
                AccountCard(model:model,tool:provider)
            }
            VStack(alignment:.leading,spacing:7) {
                instruction(1,L("Copy the prompt below. Open Plan mode and paste it with ⌘V."))
                instruction(2,L("Review it and press Send. Answer one question at a time. Examples are enough."))
                instruction(3,L("When the proposal is ready, choose Review Structure to preview the files and save a reusable template."))
            }.fixedSize(horizontal:false,vertical:true)
            HStack {
                Text(L("Interview prompt")).font(.headline)
                Spacer()
                Button { copyPrompt() } label: {
                    Label(copied ? L("Copied") : L("Copy Prompt"),systemImage:copied ? "checkmark" : "doc.on.doc")
                }.disabled(prompt.isEmpty)
            }
            ScrollView {
                Text(prompt).textSelection(.enabled).lineSpacing(3).frame(maxWidth:.infinity,alignment:.leading).padding(14)
            }.frame(minHeight:70,maxHeight:.infinity)
                .background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:10))
                .overlay(RoundedRectangle(cornerRadius:10).stroke(.quaternary))
            Text(L("Nothing is sent automatically. You can also open Plan with the prompt already filled in."))
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            HStack {
                Button(L("Design Later")) {
                    model.app?.panels["interview"]?.close()
                    model.app?.open(model.latest(space))
                }
                Spacer()
                Group {
                    Button(L("Open with Draft")) {
                        model.assist(space,mode:"plan",provider:provider,fromInterview:true)
                    }
                    Button(copied ? L("Open Plan Mode") : L("Copy & Open Plan Mode")) {
                        if !copied { copyPrompt() }
                        if copied { model.assist(space,mode:"plan",provider:provider,fromInterview:true,paste:true) }
                    }.buttonStyle(.borderedProminent)
                }.disabled(!model.providerEnabled(provider) || prompt.isEmpty)
            }
        }.padding(24)
        .onAppear {
            model.checkAccounts(["claude","codex"])
            if !model.providerEnabled("codex") && model.providerEnabled("claude") { provider="claude" }
        }
        .task(id:model.structure + model.language) {
            do {
                let result = try await Backend.call("interview")
                prompt = result["prompt"] as? String ?? ""
                copied = false
            } catch { model.report(error) }
        }
    }

    func instruction(_ n:Int,_ text:String) -> some View {
        HStack(alignment:.top,spacing:9) {
            Image(systemName:"\(n).circle.fill").foregroundStyle(Color.accentColor)
            Text(text)
        }
    }

    func copyPrompt() {
        let board = NSPasteboard.general
        board.clearContents()
        copied = board.setString(prompt,forType:.string)
        if !copied { model.report(Failure("Could not copy the prompt. Use Open with Draft instead.")) }
    }
}
