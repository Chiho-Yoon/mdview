import AppKit
import WebKit
import SwiftUI

@MainActor private final class TestPage:NSView {
    override func draw(_ dirtyRect:NSRect) {
        NSColor.white.setFill()
        bounds.fill()
        NSColor.systemIndigo.setFill()
        NSBezierPath(roundedRect:NSRect(x:42,y:470,width:355,height:66),xRadius:10,yRadius:10).fill()
        ("Offline PDF preview" as NSString).draw(at:NSPoint(x:68,y:490),
            withAttributes:[.font:NSFont.boldSystemFont(ofSize:23),.foregroundColor:NSColor.white])
        ("MDView · sample page" as NSString).draw(at:NSPoint(x:44,y:432),
            withAttributes:[.font:NSFont.systemFont(ofSize:14),.foregroundColor:NSColor.darkGray])
    }
}

extension Viewer {
    func refreshFiles(_ space: Workspace) {
        for window in windows where contexts[window]?.space.id == space.id {
            (window.contentView as? WKWebView)?.evaluateJavaScript("""
                (() => {
                    const frame = document.getElementById("doc-frame");
                    const doc = frame?.contentDocument;
                    if (!doc || doc.getElementById("editor")) return;
                    doc.getElementById('mdview-refresh')?.click();
                })()
                """)
        }
    }

    // Runs only against isolated generated fixtures. Never starts a model or Git.
    func smoke() async throws {
        let root = Backend.support.deletingLastPathComponent().appendingPathComponent("MDView-" + UUID().uuidString)
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        defer {
            try? FileManager.default.removeItem(at:root)
            try? FileManager.default.removeItem(at:Backend.support)
        }
        if CommandLine.arguments.contains("--render-previews") {
            try await renderPreviews()
        }
        var cases = [Workspace]()
        for folder in ["Research 한글 中文","Empty"] {
            let response = try await Backend.call("new", ["parent":root.path,"name":folder])
            guard let item = Workspace(response) else { throw Failure("Cannot create a test workspace.") }
            cases.append(item)
        }
        let first=cases[0], second=cases[1]
        let note = URL(fileURLWithPath:first.root).appendingPathComponent("README.md")
        try "# Hello\n\n$x^2$ and **bold**\n\n<script>window.bad=true</script>".write(to:note,atomically:true,encoding:.utf8)
        let folder = note.deletingLastPathComponent()
        let page = "<h1>Preview</h1><script>try{parent.document.body.dataset.changed='yes'}catch{}</script>"
        try page.write(to:folder.appendingPathComponent("plot.html"),atomically:true,encoding:.utf8)
        let pdf = TestPage(frame:NSRect(x:0,y:0,width:440,height:580))
        try pdf.dataWithPDF(inside:pdf.bounds).write(to:folder.appendingPathComponent("sample.pdf"))
        let symbol = NSImage(systemSymbolName:"circle",accessibilityDescription:nil)!
        let sample = NSBitmapImageRep(data:symbol.tiffRepresentation!)!.representation(using:.png,properties:[:])!
        try sample.write(to:folder.appendingPathComponent("image.png"))
        _ = try await Backend.call("trust",["id":first.id,"enabled":false])
        try await model.refresh()
        open(first); open(second); open(first)
        guard servers.count == 2, smokeWindows.count == 3 else { throw Failure("Invalid workspace count.") }
        func check(_ view: WKWebView,_ code:String) async throws {
            for _ in 0..<160 {
                if (try? await view.evaluateJavaScript(code) as? Bool) == true { return }
                try await Task.sleep(for:.milliseconds(75))
            }
            let summary = try? await view.evaluateJavaScript("""
              [location.pathname,document.body?.innerText?.slice(0,200),
              document.getElementById("doc-frame")?.contentDocument?.body?.innerText?.slice(0,180),
              document.getElementById("chat-frame")?.contentDocument?.body?.innerText?.slice(0,180)]
            """)
            throw Failure("WebKit check failed: \(code) \(String(describing:summary))")
        }
        let doc = "document.getElementById('doc-frame')?.contentDocument"
        let chat = "document.getElementById('chat-frame')?.contentDocument"
        let view = smokeWindows[0]
        try await check(view,"!!\(doc)?.querySelector('main h1') && !!\(doc)?.querySelector('.katex') && !\(doc)?.defaultView.bad")
        try await check(view,"!!\(chat)?.querySelector('.chatlist')")
        try await check(smokeWindows[1],"!!\(doc)?.querySelector('main') && !\(doc)?.querySelector('main h1')")
        try await check(smokeWindows[2],"!!\(doc)?.querySelector('.katex')")
        guard view.url?.port == smokeWindows[2].url?.port, view.url?.port != smokeWindows[1].url?.port else {
            throw Failure("Workspace ports are inconsistent.")
        }
        print("PASS: offline Markdown, math, sanitization, empty folder, shared and separate windows")
        func document(_ path: String) async throws {
            _ = try await view.callAsyncJavaScript("document.getElementById('doc-frame').src=path; return true",
                                                    arguments:["path":path],in:nil,contentWorld:.page)
        }
        try await document("/image.png")
        try await check(view,"\(doc)?.querySelector('img.preview')?.naturalWidth > 0")
        try await document("/sample.pdf")
        try await check(view,"!!\(doc)?.querySelector('iframe[data-pdf]')")
        let pdfBytes = try await view.callAsyncJavaScript("""
            const res=await fetch('/sample.pdf?raw=1');
            return res.headers.get('content-type')==='application/pdf' && (await res.text()).startsWith('%PDF-')
            """, arguments:[:],in:nil,contentWorld:.page) as? Bool
        guard pdfBytes == true else { throw Failure("Cannot retrieve PDF.") }
        if CommandLine.arguments.contains("--render-previews") { try await snapshot(view,"pdf") }
        try await document("/plot.html")
        try await check(view,"!!\(doc)?.querySelector('#html-preview[hidden]')")
        _ = try await view.evaluateJavaScript("\(doc).querySelector('#toggle-preview').click()")
        try await check(view,"\(doc)?.querySelector('#html-preview')?.contentDocument === null && !\(doc)?.body.dataset.changed")
        try await document("/README.md?edit=1")
        try await check(view,"!!\(doc)?.querySelector('#editor')")
        _ = try await view.evaluateJavaScript("(\(doc)).querySelector('#editor').value='# Saved'; \(doc).querySelector('#save-button').click()")
        try await check(view,"\(doc)?.querySelector('main h1')?.textContent === 'Saved'")
        guard try String(contentsOf:note,encoding:.utf8) == "# Saved" else { throw Failure("Local save failed.") }
        print("PASS: offline image, PDF response and frame, isolated HTML, manual editing without trust")
        let route = "/__mdview/chat?sid=c0de0001-1111-2222-3333-444444444444&setup=plan"
        lastActive = view.window
        await self.route(first.id,chat:route,newWindow:false)
        try await check(view,"\(chat)?.querySelector('#chat-mode')?.value === 'plan' && !!\(chat)?.querySelector('#chat-input')?.value")
        _ = try await view.evaluateJavaScript("(\(chat)).querySelector('#chat-input').value='Draft'")
        await self.route(first.id,chat:route,newWindow:false)
        try await check(view,"\(chat)?.querySelector('#chat-input')?.value === 'Draft'")
        try await check(smokeWindows[1],"!!\(chat)?.querySelector('.chatlist')")
        await self.route(first.id,chat:route,newWindow:true)
        guard smokeWindows.count == 4 else { throw Failure("Incorrect notification routing") }
        try await check(smokeWindows[3],"!!\(chat)?.querySelector('#chat-input')")
        guard !FileManager.default.fileExists(atPath:first.root + "/.mdview") else { throw Failure("Workspace data leak") }
        print("PASS: notification routing and research setup in Plan mode")
        try await self.checkProposal(view:view,space:first)
        let newRoute = "/__mdview/chat?sid=00ab0001-1111-2222-3333-444444444444&setup=chat"
        open(second,chat:newRoute,setup:true,editDefault:true)
        let editor = smokeWindows[4]
        try await check(editor,"\(chat)?.querySelector('#chat-mode')?.value === 'manual' && !!\(chat)?.querySelector('#chat-input')?.value")
        try await self.checkProposal(view:editor,space:second)
        let expected = try await Backend.call("preview",["id":first.id,"layout":model.builtin])
        guard let changes = expected["changes"] as? [String], changes.contains("Keep  README.md") else {
            throw Failure("No file conflict preview.")
        }
        _ = try await Backend.call("apply",["id":first.id,"layout":model.builtin,"expected":changes])
        _ = try await Backend.call("project",["id":first.id,"name":"한글 研究","action":"new"])
        let record = try await Backend.call("projects",["id":first.id])
        guard (record["items"] as? [JSON])?.first?["name"] as? String == "한글 研究",
              try String(contentsOf:note,encoding:.utf8).hasPrefix("# Saved"),
              try FileManager.default.contentsOfDirectory(atPath:second.root).isEmpty else {
            throw Failure("Research preview or workspace isolation failed.")
        }
        print("PASS: Plan and Chat proposal review, separate default editor, research creation and isolation")
        let created = try await Backend.call("document",["id":second.id,"path":second.root+"/中文 + 한글 #1.md"])
        guard let newDoc = created["url"] as? String else { throw Failure("No document URL.") }
        open(second,doc:newDoc)
        try await check(smokeWindows[5],"!!\(doc)?.querySelector('#editor')")
        print("PASS: new document with spaces, punctuation and a Unicode filename")
        if CommandLine.arguments.contains("--render-previews") {
            let overview = folder.appendingPathComponent("Overview.md")
            try """
                # Field notes

                Three sampling sites share a calibration log and a common analysis protocol.
                See the [shared instructions](docs/SHARED.md) before adding a new series.

                ## This week

                | Site | Samples | Status |
                | --- | ---: | --- |
                | Orchard | 24 | Reviewed |
                | Hilltop | 18 | In progress |
                | River | 16 | Planning |

                ## Calibration

                Use the mean of the repeated measurements as a reference.

                $$
                \\bar{x}=\\frac{1}{n}\\sum_{i=1}^{n} x_i
                $$

                ## Next steps

                - Review the calibration notes.
                - Compare the results across all three sites.
                - Record open questions in the project status.
                """.write(to:overview,atomically:true,encoding:.utf8)
            let sample = smokeWindows[2]
            _ = try await sample.evaluateJavaScript("document.getElementById('doc-frame').src='/Overview.md'")
            try await check(sample,"\(doc)?.querySelector('h1')?.textContent === 'Field notes' && !!\(doc)?.querySelector('.katex')")
            try await check(sample,"!!\(chat)?.querySelector('.chatlist')")
            try await snapshot(sample,"workspace")
        }

        for server in servers.values { server.stop() }
        try await Task.sleep(for:.milliseconds(650))
    }

    private func checkProposal(view:WKWebView,space:Workspace) async throws {
        let result = try await view.callAsyncJavaScript("""
            const ctx=document.getElementById('chat-frame').contentWindow;
            const d=ctx.document;
            const block=d.createElement('div');
            block.className='msg';
            const fence=String.fromCharCode(96).repeat(3);
            block.innerHTML=ctx.mdviewChatRenderer("")(fence+'json\\n'+layout+'\\n'+fence);
            d.getElementById('chat-log').append(block);
            return !!block.querySelector('pre code');
            """,arguments:["layout":model.builtin],in:nil,contentWorld:.page) as? Bool
        guard result == true, let window = view.window else { throw Failure("JSON proposal rendering failed.") }
        lastActive = window
        reviewSuggestion(space)
        for _ in 0..<80 {
            if let panel = panels["layout"] {
                guard panel.title == (defaultEditors.contains(window) ? "Default Research Structure" : "Research Setup — "+space.title)
                else { throw Failure("Wrong structure editor.") }
                panel.close()
                return
            }
            try await Task.sleep(for:.milliseconds(50))
        }
        throw Failure("The layout review window did not open.")
    }

    // Render this test process's SwiftUI views offscreen. Never capture the desktop.
    private var output:URL {
        URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
            .appendingPathComponent(".build/previews")
    }
    private func snapshot(_ webView:WKWebView,_ name:String) async throws {
        try await Task.sleep(for:.milliseconds(700))
        let config = WKSnapshotConfiguration()
        config.snapshotWidth = name == "pdf" ? 550 : 880
        let preview = try await webView.takeSnapshot(configuration:config)
        if let bytes = preview.tiffRepresentation, let bitmap = NSBitmapImageRep(data:bytes) {
            try bitmap.representation(using:.png,properties:[:])?.write(to:output.appendingPathComponent(name+".png"),options:.atomic)
        }
    }
    private func renderPreviews() async throws {
        let path = output
        try FileManager.default.createDirectory(at:path,withIntermediateDirectories:true)
        func draw<V:View>(_ name:String,_ w:CGFloat,_ h:CGFloat,@ViewBuilder content:()->V) async throws {
            let host = NSHostingView(rootView:content().frame(width:w,height:h).background(Color(nsColor:.windowBackgroundColor)))
            let frame = NSRect(x:0,y:0,width:w,height:h)
            let window = NSWindow(contentRect:frame,styleMask:[.titled],backing:.buffered,defer:false)
            window.isReleasedWhenClosed=false
            window.contentView=host
            host.frame=frame
            host.layoutSubtreeIfNeeded()
            try await Task.sleep(for:.milliseconds(220))
            window.displayIfNeeded()
            guard let image = host.bitmapImageRepForCachingDisplay(in:host.bounds) else { throw Failure("No test image.") }
            host.cacheDisplay(in:host.bounds,to:image)
            try image.representation(using:.png,properties:[:])?.write(to:path.appendingPathComponent(name+".png"),options:.atomic)
            window.close()
        }
        try await draw("welcome",720,460){ Welcome(model:model) }
        try await draw("new-research",640,585){ NewWorkspace(model:model,clone:false,research:true) }
        try await draw("default-structure",820,650){
            LayoutEditor(model:model,space:nil,text:model.builtin,saveAsDefault:true)
        }
        try await draw("settings",840,590){ SettingsView(model:model,selection:"Research") }
        try await draw("assistants",840,590){ SettingsView(model:model,selection:"AI Assistants") }
    }
}
