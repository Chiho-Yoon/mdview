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
        ("mdview · sample page" as NSString).draw(at:NSPoint(x:44,y:432),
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
                    if (doc.querySelector(".workspace-intro")) { frame.contentWindow.location.reload(); return; }
                    doc.getElementById('mdview-refresh')?.click();
                })()
                """)
        }
    }

    // Runs only against isolated generated fixtures. Never starts a model or Git.
    func smoke() async throws {
        let root = Backend.support.deletingLastPathComponent().appendingPathComponent("mdview-" + UUID().uuidString)
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        defer {
            try? FileManager.default.removeItem(at:root)
            try? FileManager.default.removeItem(at:Backend.support)
        }
        if CommandLine.arguments.contains("--render-previews") {
            try await renderPreviews()
        }
        try checkAppIcon()
        try await checkSetup(root)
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
            let ready = servers.values.filter { $0.origin != nil }.count
            throw Failure("WebKit check failed with \(ready)/\(servers.count) servers ready: \(code) \(String(describing:summary))")
        }
        let doc = "document.getElementById('doc-frame')?.contentDocument"
        let chat = "document.getElementById('chat-frame')?.contentDocument"
        let view = smokeWindows[0]
        try await check(view,"!!\(doc)?.querySelector('main h1') && !!\(doc)?.querySelector('.katex') && !\(doc)?.defaultView.bad")
        try await check(view,"!!\(chat)?.querySelector('.chatlist')")
        try await check(smokeWindows[1],"!!\(doc)?.querySelector('main') && !\(doc)?.querySelector('main h1')")
        try await check(smokeWindows[1],"\(doc)?.querySelector('.workspace-intro h2')?.textContent === 'Start with one note' && !!\(doc)?.querySelector('a[href=\"mdview://document\"]')")
        if CommandLine.arguments.contains("--render-previews") { try await snapshot(smokeWindows[1],"empty") }
        let late = try await Backend.call("new",["parent":root.path,"name":"나의 첫 연구"])
        guard let personal = Workspace(late) else { throw Failure("Missing additional workspace.") }
        open(personal)
        guard let extra = smokeWindows.popLast(), servers.count == 3 else { throw Failure("Missing third workspace.") }
        try await check(extra,"!!\(doc)?.querySelector('.workspace-intro h2') && !!\(chat)?.querySelector('.chatlist')")
        guard extra.url?.port != view.url?.port, extra.url?.port != smokeWindows[1].url?.port else {
            throw Failure("A third folder must have an independent server.")
        }
        print("PASS: opening an additional workspace after two other servers are already running")
        try await check(smokeWindows[2],"!!\(doc)?.querySelector('.katex')")
        guard view.url?.port == smokeWindows[2].url?.port, view.url?.port != smokeWindows[1].url?.port else {
            throw Failure("Workspace ports are inconsistent.")
        }
        print("PASS: offline Markdown, math, sanitization, empty folder, shared and separate windows")
        try await checkFind(view,check:check)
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
        try await check(view,"!!\(doc)?.querySelector('#editor') && !\(doc).defaultView.mdviewFind")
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
        let record = try await Backend.call("structure",["id":first.id])
        guard record["structure"] is JSON, record["items"] == nil,
              try FileManager.default.contentsOfDirectory(atPath:first.root+"/projects").isEmpty,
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
            // Documentation fixtures live in the smoke-test WebView only. Never start an assistant.
            _ = try await sample.evaluateJavaScript("window.mdviewOpenChat('/__mdview/chat?sid=c0de0001-1010-2222-3333-444444444444')")
            try await check(sample,"!!\(chat)?.querySelector('#chat-log') && !\(chat)?.querySelector('#chat-title').textContent.includes('…')")
            _ = try await sample.evaluateJavaScript("""
                window.previewChat = document.getElementById('chat-frame').contentDocument;
                previewChat.getElementById('chat-banner').hidden = true;
                previewChat.getElementById('chat-title').textContent = 'Planning the site comparison';
                previewChat.getElementById('chat-log').innerHTML =
                  '<div class="msg user">Read Overview.md. What should I check before comparing the three sites?</div>' +
                  '<div class="msg"><p>Start with the shared calibration log. Check that all three sites used the same units and reference.</p>' +
                  '<p>Only <strong>Orchard</strong> is marked as reviewed. Confirm the 18 Hilltop samples and check whether the 16 River samples are planned or already collected.</p>' +
                  '<p>Record those answers in the project status so the next session can pick up there.</p></div>';
                true
                """)
            try await snapshot(sample,"guide")
        }
        try await model.chooseLanguage("ko")
        try "# Save\n\n다음에 할 일과 판단 근거를 남깁니다.\n\n$x^2$".write(
            to:folder.appendingPathComponent("Save.md"),atomically:true,encoding:.utf8)
        try "Save".write(to:folder.appendingPathComponent("Edit"),atomically:true,encoding:.utf8)
        let planRoute = "/__mdview/chat?sid=c0de0001-7777-2222-3333-444444444444&setup=plan"
        open(first,doc:"/Save.md",chat:planRoute,setup:true)
        guard let korean = smokeWindows.last else { throw Failure("Missing Korean window.") }
        try await check(korean,"\(doc)?.documentElement.lang === 'ko' && \(doc)?.querySelector('main h1')?.textContent === 'Save' && !!\(doc)?.querySelector('.katex')")
        try await check(korean,"\(doc)?.querySelector('.tools a[href*=edit]')?.textContent === '편집' && Array.from(\(doc).querySelectorAll('nav .row .nm')).some(n => n.textContent.trim() === 'Edit')")
        try await check(korean,"\(chat)?.querySelector('#chat-mode')?.value === 'plan' && \(chat)?.querySelector('#chat-input')?.value.includes('root README.md') && \(chat)?.querySelector('#chat-send')?.textContent === '전송' && !\(chat)?.querySelector('#chat-log').children.length")
        print("PASS: Korean controls, untranslated file names and content, separate Plan draft without automatic send")
        try await checkChatFind(korean,check:check)
        if CommandLine.arguments.contains("--render-previews") {
            open(personal,chat:"/__mdview/chats?welcome=empty")
            let blank = smokeWindows.last!
            try await check(blank,"\(doc)?.querySelector('.workspace-intro h2')?.textContent === '메모 한 장으로 시작해 보세요' && !!\(chat)?.querySelector('.chatlist')")
            try await check(blank,"!!\(chat)?.querySelector('.project-invite') && \(chat)?.querySelectorAll('.newchat').length === 2")
            try await snapshot(blank,"empty-ko")
            let notesFolder = URL(fileURLWithPath:personal.root)
            for directory in ["data", "reports", "scripts"] {
                try FileManager.default.createDirectory(at:notesFolder.appendingPathComponent(directory),withIntermediateDirectories:true)
            }
            try "# 기록 규칙".write(to:notesFolder.appendingPathComponent("Protocol.md"),atomically:true,encoding:.utf8)
            try "# 진행 상황".write(to:notesFolder.appendingPathComponent("STATUS.md"),atomically:true,encoding:.utf8)
            try """
                # 실험 기록

                **오늘의 목표**  센서의 측정값을 비교해 결과 표를 완성합니다.

                ## 결정과 근거

                원본 데이터는 그대로 두고 결과 표에 단위를 표시합니다.
                결측값은 평균 계산에서 제외하고 빠진 이유를 함께 적습니다.

                | 센서 | 유효한 측정값 | 평균 |
                | --- | ---: | ---: |
                | A | 3 | 22 °C |
                | B | 2 | 23 °C |

                $$\\bar{x}=\\frac{1}{n}\\sum_{i=1}^{n}x_i$$

                ## 다음에 할 일

                - 원본과 결과 표의 단위를 대조합니다.
                - 빠진 값이 있는 이유를 실험 노트에서 찾습니다.
                """.write(to:notesFolder.appendingPathComponent("Notes.md"),atomically:true,encoding:.utf8)
            open(personal,doc:"/Notes.md")
            guard let home = smokeWindows.last else { throw Failure("Missing workspace preview.") }
            try await check(home,"!!\(chat)?.querySelector('.chatlist') && !!\(doc)?.querySelector('.katex')")
            try await snapshot(home,"workspace-ko")
            _ = try await home.evaluateJavaScript("window.mdviewOpenChat('/__mdview/chat?sid=c0de0001-1010-2222-3333-444444444444')")
            try await check(home,"!!\(chat)?.querySelector('#chat-log') && !\(chat)?.querySelector('#chat-title').textContent.includes('…')")
            _ = try await home.evaluateJavaScript("""
                window.previewChat = document.getElementById('chat-frame').contentDocument;
                window.previewDoc = document.getElementById('doc-frame').contentDocument;
                previewChat.getElementById('chat-banner').hidden = true;
                previewChat.getElementById('chat-title').textContent = '센서 측정값 비교';
                previewChat.getElementById('chat-log').innerHTML =
                  '<div class="msg user">Notes.md를 읽고 센서 A와 B의 측정값을 비교해 줘. 보고서에 적기 전에 확인할 점도 알려 줘.</div>' +
                  '<div class="msg"><p>센서 A는 평균 22 °C, 센서 B는 평균 23 °C입니다.</p>' +
                  '<p>B가 1 °C 높지만 유효한 값은 A가 3개, B가 2개예요. 같은 시간에 측정한 값끼리 비교했는지 확인해 주세요.</p>' +
                  '<p>빠진 값의 원인을 찾으면 <strong>STATUS.md</strong>에 기록해 두세요. 다음 대화에서 비교에 쓴 기준을 바로 확인할 수 있어요.</p></div>';
                true
                """)
            try await snapshot(home,"guide-ko")
            _ = try await home.evaluateJavaScript("""
                for (const page of [previewDoc, previewChat]) {
                  page.defaultView.mdviewFind();
                  const field = page.querySelector('#mdv-find input');
                  field.value = '센서';
                  field.dispatchEvent(new Event('input'));
                }
                true
                """)
            try await check(home,"previewDoc.querySelector('#mdv-find span')?.textContent==='1 / 2' && previewChat.querySelector('#mdv-find span')?.textContent==='1 / 3'")
            try await snapshot(home,"find-ko")
        }
        // A custom URL in a child frame can be blocked by frame-src before AppKit sees it.
        // Exercise both icons while disconnected, not just the ordinary in-frame chat URL.
        open(first,chat:"/__mdview/chats?welcome=research")
        guard let guided = smokeWindows.last else { throw Failure("Missing chat list.") }
        try await check(guided,"!!\(chat)?.querySelector('.project-invite') && \(chat)?.querySelectorAll('.newchat').length === 2")
        for provider in ["codex","claude"] {
            _ = try await guided.evaluateJavaScript("\(chat).querySelector('.newchat .\(provider)').click()")
            for _ in 0..<60 where panels["settings"] == nil { try await Task.sleep(for:.milliseconds(50)) }
            guard let settings = panels["settings"] else { throw Failure("The \(provider) + did not open Settings.") }
            settings.close()
            try await check(guided,"!!\(chat)?.querySelector('.project-invite')")
        }
        guard !model.latest(first).trusted else { throw Failure("Opening settings changed folder trust.") }
        print("PASS: both disconnected + links reach native Settings without granting trust")
        try await checkInterview(personal,check:check)
        try await model.chooseLanguage("en")

        for server in servers.values { server.stop() }
        try await Task.sleep(for:.milliseconds(650))
    }

    private func checkFind(_ view:WKWebView,check:(WKWebView,String) async throws -> Void) async throws {
        guard let about = NSApp.mainMenu?.items.first?.submenu?.items.first(where:{
            $0.action == #selector(Viewer.showAbout(_:))
        }), about.title == L("About mdview") else { throw Failure("Missing About menu.") }
        guard let updates = NSApp.mainMenu?.items.first?.submenu?.items.first(where:{
            $0.action == #selector(Viewer.checkForAppUpdates(_:))
        }), updates.title == L("Check for Updates…") else { throw Failure("Missing update menu.") }
        guard let web = view as? ViewerWebView,
              let item = NSApp.mainMenu?.items.flatMap({ $0.submenu?.items ?? [] })
                .first(where:{ $0.action == #selector(ViewerWebView.findInPane(_:)) }),
              item.keyEquivalent == "f", item.keyEquivalentModifierMask == .command
        else { throw Failure("Missing Find shortcut.") }
        let _ = try await web.evaluateJavaScript("""
            window.doc = document.getElementById('doc-frame').contentDocument;
            window.list = document.getElementById('chat-frame').contentDocument;
            doc.defaultView.focus();
            window.findText = (page, text) => {
                const field = page.querySelector('#mdv-find input');
                field.value = text;
                field.dispatchEvent(new Event('input'));
            };
            window.hitCount = page => page.querySelector('#mdv-find span')?.textContent;
            window.pressKey = (page, key, options={}) => page.activeElement.dispatchEvent(
                new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...options}));
            true
            """)
        web.findInPane(nil)
        try await check(web,"doc.activeElement?.placeholder === 'Find in document' && !list.querySelector('#mdv-find')")
        _ = try await web.evaluateJavaScript("findText(doc,'AND BOLD')")
        try await check(web,"hitCount(doc)==='1 / 1' && !!doc.querySelector('#md strong') && !!doc.querySelector('.katex')")
        _ = try await web.evaluateJavaScript("""
            pressKey(doc,'Escape');
            list.querySelector('.chatlist').innerHTML = '<div>One folder</div><div hidden>Two folders</div>';
            pressKey(list,'f',{ctrlKey:true,code:'KeyF'});
            findText(list,'folder')
            """)
        try await check(web,"hitCount(list)==='1 / 1' && doc.getElementById('mdv-find').hidden")
        _ = try await web.evaluateJavaScript("list.querySelector('.chatlist > [hidden]').hidden = false")
        try await check(web,"hitCount(list)==='1 / 2'")
        _ = try await web.evaluateJavaScript("pressKey(list,'Escape'); list.querySelector('.chatlist').replaceChildren()")
        print("PASS: native Find, formatted Markdown and filtered chat list")
    }

    private func checkChatFind(_ web:WKWebView,check:(WKWebView,String) async throws -> Void) async throws {
        _ = try await web.evaluateJavaScript("""
            window.chat = document.getElementById('chat-frame').contentDocument;
            window.doc = document.getElementById('doc-frame').contentDocument;
            window.logNode = chat.getElementById('chat-log');
            window.draft = chat.getElementById('chat-input').value;
            window.key = (page,value,options={}) => page.activeElement.dispatchEvent(
              new KeyboardEvent('keydown',{key:value,bubbles:true,cancelable:true,...options}));
            window.typeFind = (page,value) => {
              const field = page.querySelector('#mdv-find input');
              field.value = value;
              field.dispatchEvent(new Event('input'));
            };
            logNode.innerHTML = '<div class="msg user">판단 근거는 어디에 남기면 될까요?</div>' +
                '<div class="msg"><p>결정과 <strong>판단 근거</strong>를 함께 기록하세요.</p>' +
                '<details><summary>예시</summary><pre>원본 데이터를 보존하기로 한 판단 근거</pre></details></div>';
            key(doc,'f',{metaKey:true,code:'KeyF'});
            typeFind(doc,'판단 근거');
            chat.defaultView.focus();
            chat.body.tabIndex = -1;
            chat.body.focus();
            window.mdviewFind();
            true
            """)
        try await check(web,"chat.activeElement?.placeholder==='대화에서 찾기' && doc.querySelector('#mdv-find input')?.placeholder==='문서에서 찾기'")
        _ = try await web.evaluateJavaScript("""
            window.sentKeys = [];
            chat.addEventListener('keydown', e => sentKeys.push(e.key));
            window.countFind = () => chat.querySelector('#mdv-find span').textContent;
            typeFind(chat,'판단 근거');
            key(chat,'Enter',{isComposing:true});
            key(chat,'Enter',{ctrlKey:true})
            """)
        try await check(web,"countFind()==='1 / 3' && !logNode.querySelector('details').open && doc.querySelector('#mdv-find span').textContent==='1 / 1'")
        _ = try await web.evaluateJavaScript("key(chat,'Enter',{shiftKey:true})")
        try await check(web,"countFind()==='3 / 3' && logNode.querySelector('details').open")
        _ = try await web.evaluateJavaScript("key(chat,'Enter'); logNode.insertAdjacentHTML('beforeend','<p>추가 판단 근거 [a+b]</p>')")
        try await check(web,"countFind()==='1 / 4' && chat.activeElement.closest('#mdv-find') !== null")
        _ = try await web.evaluateJavaScript("typeFind(chat,'[a+b]')")
        try await check(web,"countFind()==='1 / 1'")
        _ = try await web.evaluateJavaScript("typeFind(chat,'root README.md')")
        try await check(web,"countFind()==='0 / 0'")
        _ = try await web.evaluateJavaScript("key(chat,'Escape'); key(doc,'Escape')")
        try await check(web,"!sentKeys.length && chat.getElementById('mdv-find').hidden && chat.getElementById('chat-input').value===draft && !chat.defaultView.CSS.highlights?.has('mdv-match')")
        _ = try await web.evaluateJavaScript("logNode.replaceChildren()")
        print("PASS: independent Korean Find, IME, wraparound, disclosure, live results, literal text, draft and Esc")
    }

    // Exercise the real SwiftUI → WebKit handoff in the very same NSWindow.
    // Everything here (including the CLI catalog) lives under the smoke-test home.
    private func checkInterview(_ space:Workspace,check:(WKWebView,String) async throws -> Void) async throws {
        let settings = Backend.support.appendingPathComponent("settings.json")
        let catalog = Backend.support.appendingPathComponent(".codex")
        try FileManager.default.createDirectory(at:catalog,withIntermediateDirectories:true)
        try """
            {"models":[{"visibility":"list","slug":"example-a","display_name":"Example A"},
                       {"visibility":"list","slug":"example-b","display_name":"Example B"}]}
            """.write(to:catalog.appendingPathComponent("models_cache.json"),atomically:true,encoding:.utf8)
        let previews = CommandLine.arguments.contains("--render-previews")
        var reviewedID = ""
        for code in ["ko","en"] {
            let ko = code == "ko"
            let suffix = ko ? "-ko" : ""
            try await model.chooseLanguage(code)
            var prefs = try JSONSerialization.jsonObject(with:Data(contentsOf:settings)) as! JSON
            prefs["codexEnabled"] = ko
            prefs["codexPath"] = "/usr/bin/false"
            prefs["claudeEnabled"] = true
            prefs["claudePath"] = "/usr/bin/false"
            try JSONSerialization.data(withJSONObject:prefs).write(to:settings,options:.atomic)
            try await model.refresh()
            wizard(.history)
            guard let panel = panels["wizard"] else { throw Failure("Missing workspace wizard.") }
            panel.contentView?.layoutSubtreeIfNeeded()
            try await Task.sleep(for:.milliseconds(200))
            let start = panel.contentLayoutRect.size
            guard start.height <= 601, start.width <= 721 else { throw Failure("Oversized wizard \(start)") }
            interview(space,continuingWizard:true)
            guard panels["interview"+space.id] === panel, panels["wizard"] == nil,
                  let session = interviewViews[space.id] else { throw Failure("Interview left the wizard window.") }
            for _ in 0..<120 {
                panel.contentView?.layoutSubtreeIfNeeded()
                if session.view != nil || !session.problem.isEmpty { break }
                try await Task.sleep(for:.milliseconds(60))
            }
            guard let view = session.view else { throw Failure("No embedded chat. \(session.problem)") }
            try await check(view,"""
                !!document.getElementById('interview-setup') && !document.getElementById('interview-prompt') &&
                document.getElementById('chat-mode').value === 'plan' && document.getElementById('chat-mode').disabled &&
                !document.getElementById('meter') && !document.getElementById('meter-horse') &&
                document.getElementById('chat-model').options.length > 1 && document.getElementById('chat-send').disabled &&
                !document.getElementById('chat-log').children.length
                """)
            if ko {
                try await check(view,"getComputedStyle(document.querySelector('#interview-controls .codex')).backgroundImage.includes('Blossom')")
            } else {
                try await check(view,"!!document.querySelector('#interview-controls .claude')")
            }
            let size = panel.contentLayoutRect.size
            guard view.window === panel, size.height <= 621, size.width <= 741, view.bounds.height > 200 else {
                throw Failure("Incorrect interview size \(size), web \(view.bounds.size)")
            }
            // Intercept only this fixture page. The real wizard and chat controls still
            // construct the request, send it and consume the mock provider's stream.
            func perform(_ script:String, _ args:JSON = [:]) async throws {
                _ = try await view.callAsyncJavaScript(script,arguments:args,in:nil,contentWorld:.page)
            }
            try await perform("""
                window.byId = id => document.getElementById(id);
                window.stepIs = n => byId("interview-setup")?.dataset.step === String(n);
                window.choose = i => document.querySelectorAll(".interview-options input")[i].click();
                window.tap = id => byId("interview-" + id).click();
                window.enter = (id,text) => {
                  const field = byId("interview-" + id);
                  field.value = text;
                  field.dispatchEvent(new Event("input"));
                };
                window.requests = [];
                window.fetch = async (url, opts) => {
                  if (url === "/__mdview/chat/send") requests.push(JSON.parse(opts.body));
                  return {json:async () => window.rejectNext ? {ok:false,error:"unreachable"} : {ok:true,offset:0}};
                };
                window.EventSource = class {
                  constructor() { window.fixtureStream = this; }
                  close() {}
                };
                window.model = byId("chat-model");
                model.selectedIndex = 1;
                model.dispatchEvent(new Event("change"));
                tap("direct");
                """)
            try await check(view,"stepIs(4) && !!byId('interview-start') && !requests.length && byId('interview-prompt').value.includes('root README.md')")
            try await perform("""
                tap("back"); tap("next"); tap("back"); choose(1); tap("unsure");
                tap("direct");
                window.handwritten = "Fixture " + byId("interview-prompt").value;
                enter("prompt",handwritten);
                tap("back"); choose(0); tap("direct");
                """)
            try await check(view,"byId('interview-start').disabled && byId('interview-prompt').readOnly && !requests.length")
            try await perform("tap('keep')")
            try await check(view,"!byId('interview-start').disabled && byId('interview-prompt').value === handwritten")
            try await perform("tap('back'); tap('unsure'); tap('direct'); tap('reset'); tap('back')")
            try await check(view,"stepIs(1) && !document.querySelector('.interview-options input:checked') && byId('interview-unsure').checked")
            try await perform("choose(0); choose(1); choose(7)")
            try await check(view,"!byId('interview-unsure').checked && byId('interview-setup').dataset.dirty === 'true' && !!document.querySelector('.interview-tip').textContent")
            if previews { try await captureInterview(panel,view,"interview-ready"+suffix) }
            panel.setContentSize(NSSize(width:640,height:420))
            panel.contentView?.layoutSubtreeIfNeeded()
            try await check(view,"innerWidth <= 640 && document.documentElement.scrollWidth <= innerWidth && byId('interview-next').getBoundingClientRect().bottom <= innerHeight && document.querySelector('.interview-page').scrollHeight > document.querySelector('.interview-page').clientHeight")
            panel.setContentSize(size)
            panel.contentView?.layoutSubtreeIfNeeded()
            try await perform("""
                tap("next"); choose(1); choose(3); choose(5);
                const group = byId("interview-group");
                group.selectedIndex = 3;
                group.dispatchEvent(new Event("change"));
                window.groupName = group.value;
                enter("other", note);
                window.noteText = note;
                """, ["note":ko ? "분석을 반복할 때 입력 조건을 남겨요." : "I record input settings for repeated analyses."])
            try await check(view,"stepIs(2) && !requests.length && !byId('interview-prompt')")
            if previews { try await captureInterview(panel,view,"interview-methods"+suffix) }
            try await perform("tap('next'); choose(0); choose(2); choose(4)")
            try await check(view,"stepIs(3) && !requests.length && !byId('interview-start')")
            if previews { try await captureInterview(panel,view,"interview-roles"+suffix) }
            try await perform(#"""
                tap("next");
                const original = byId("interview-prompt").value;
                enter("prompt", original.replace("\n\n{", "\n\n" + extra + "\n\n{"));
                window.customText = extra;
                tap("back"); tap("back");
                """#, ["extra":ko ? "예시는 짧게 보여 주세요." : "Please keep the examples short."])
            try await check(view,"stepIs(2) && byId('interview-other').value === noteText && byId('interview-group').value === groupName")
            try await perform("""
                tap("next");
                choose(1);
                window.roleText = document.querySelectorAll(".interview-options label")[1].textContent;
                tap("next");
                if (!byId("interview-prompt").value.includes(roleText)) throw Error("Edited instructions hid a new answer");
                tap("back"); choose(1);
                window.roleText = document.querySelector(".interview-options label").textContent;
                tap("next");
                byId("interview-prompt").dispatchEvent(new KeyboardEvent("keydown",{bubbles:true,key:"Enter",ctrlKey:true}));
                window.reviewed = byId("interview-prompt").value;
                """)
            try await check(view,"""
                stepIs(4) && !requests.length && byId('interview-prompt').scrollHeight > byId('interview-prompt').offsetHeight &&
                reviewed.includes(roleText) && reviewed.includes(groupName) && reviewed.includes(noteText) &&
                reviewed.includes(customText) && reviewed.includes('root README.md') && !reviewed.includes('Fixture ') &&
                byId('interview-start').getBoundingClientRect().bottom <= innerHeight
                """)
            if previews {
                try await captureInterview(panel,view,"interview-prompt"+suffix)
                guard let prompt = try await view.evaluateJavaScript("window.reviewed") as? String else {
                    throw Failure("Missing reviewed interview prompt.")
                }
                try prompt.write(to:output.appendingPathComponent("interview-\(code).txt"),atomically:true,encoding:.utf8)
            }
            try await perform("""
                enter('prompt','   '); tap('start');
                if (requests.length) throw Error("Sent an empty prompt");
                enter('prompt',reviewed);
                window.rejectNext = true;
                tap("start"); tap("start");
                """)
            try await check(view,"requests.length === 1 && !byId('interview-start').disabled && !model.disabled && byId('interview-prompt').value === reviewed && !!byId('chat-status').textContent && !byId('chat-log').children.length")
            try await perform("""
                window.rejectNext = false;
                requests.length = 0;
                tap("start"); tap("start");
                """)
            try await check(view,"""
                requests.length === 1 && requests[0].startInterview && requests[0].text === reviewed &&
                requests[0].mode === 'plan' && requests[0].model === model.options[1].value &&
                !requests[0].images.length && !requests[0].files.length &&
                document.querySelector(".msg.user pre").textContent === reviewed &&
                !byId('interview-setup') && !byId('chat-input').disabled && !byId('chat-input').value &&
                !byId('chat-send').disabled && !!window.fixtureStream
                """)
            try await perform("""
                let n = 0;
                window.fixtureEvent = e => window.fixtureStream.onmessage({data:JSON.stringify({o:++n,e})});
                fixtureEvent({k:"turn_start",t:reviewed});
                fixtureEvent({k:"meter",n:555});
                fixtureEvent({k:"text",id:"first",t:question});
                fixtureEvent({k:"done",subtype:"success"});
                """,["question":ko ? "새 대화마다 배경 설명을 반복하고, 전에 내린 결정의 이유를 찾기 어려우셨군요. **며칠 뒤 연구를 이어갈 때 가장 먼저 확인하는 기록은 무엇인가요?**\n\n예를 들어 지난번에 멈춘 지점이나 다음 할 일, 분석 조건일 수 있어요." : "You often have to repeat the background and recover the reasons for past decisions. **When you return to research after a few days, what do you look for first?**\n\nFor example, the last step you finished, the next task or the inputs to your analysis."])
            try await check(view,"""
                !!document.querySelector("#chat-log .msg:not(.user)") &&
                document.querySelectorAll(".msg.user").length === 1 &&
                document.querySelector(".msg.user pre").textContent === reviewed &&
                !document.querySelector("#meter") && !window.mdviewProposal()
                """)
            guard !session.canReview else { throw Failure("Premature review.") }
            if previews { try await captureInterview(panel,view,"interview-chat"+suffix) }
            try await perform("""
                byId("chat-input").value = answer;
                window.replyText = answer;
                byId("chat-send").click();
                """,["answer":ko ? "마지막으로 확인한 내용과 다음 할 일이요." : "My last check and the next task."])
            try await check(view,"requests.length === 2 && !requests[1].startInterview && requests[1].text === replyText && requests[1].mode === 'plan'")
            try await perform("fixtureEvent({k:'turn_start',t:replyText})")
            _ = try await view.callAsyncJavaScript("""
                const fence = String.fromCharCode(96).repeat(3);
                fixtureEvent({k:"text",id:"draft",plan:true,t:fence+"json\\n"+layout+"\\n"+fence});
                fixtureEvent({k:"done",subtype:"success"});
                """,arguments:["layout":model.builtin],in:nil,contentWorld:.page)
            try await check(view,"!!window.mdviewProposal() && !document.querySelector('.plan-actions') && !!document.querySelector('.interview-proposal details:not([open])')")
            _ = try await view.evaluateJavaScript("document.querySelector('.interview-proposal details').open=true")
            try await check(view,"document.documentElement.scrollHeight > innerHeight")
            _ = try await view.evaluateJavaScript("document.querySelector('.interview-proposal details').open=false")
            for _ in 0..<60 where !session.canReview { try await Task.sleep(for:.milliseconds(50)) }
            guard session.canReview, size == panel.contentLayoutRect.size else { throw Failure("No proposal or unexpected resizing.") }
            if previews { try await captureInterview(panel,view,"interview-review"+suffix) }
            panel.setContentSize(NSSize(width:640,height:420))
            panel.contentView?.layoutSubtreeIfNeeded()
            try await check(view,"innerWidth <= 640 && innerHeight <= 300 && document.documentElement.scrollWidth <= innerWidth && document.getElementById('chat-send').getBoundingClientRect().bottom <= innerHeight")
            panel.setContentSize(size)
            panel.contentView?.layoutSubtreeIfNeeded()
            reviewSuggestion(space,interview:session)
            for _ in 0..<60 where panels["layout"] == nil { try await Task.sleep(for:.milliseconds(50)) }
            guard let layout = panels["layout"], !FileManager.default.fileExists(atPath:space.root+"/README.md")
            else { throw Failure("Incorrect interview review target or premature write.") }
            let design = DesignSource(space:space,sid:session.sid,view:view)
            guard !session.sid.isEmpty, await design.currentWindow() === panel else {
                throw Failure("Review lost the design chat identity.")
            }
            reviewedID = session.sid
            layout.close()
            panel.close()
            guard interviewViews[space.id] == nil else { throw Failure("The interview did not close.") }
            print("PASS: \(code) wizard \(start) → Plan interview \(size), workflow choices, edited prompt, single send, retry, reply, review without writes")
        }
        try await model.chooseLanguage("ko")
        let result = try await Backend.call("preview",["id":space.id,"layout":model.builtin])
        guard let changes = result["changes"] as? [String], let guide = result["readme"] as? String,
              guide.contains("폴더 구조"), guide.contains("동작 방식") else { throw Failure("Missing workspace guide.") }
        _ = try await Backend.call("apply",["id":space.id,"layout":model.builtin,"expected":changes,"designID":reviewedID])
        let data = Backend.support.appendingPathComponent("workspaces/"+space.id)
        guard !FileManager.default.fileExists(atPath:data.appendingPathComponent("interviews.json").path) else {
            throw Failure("Completed wizard attempts were not retired.")
        }
        print("PASS: native review targets the correct design and removes all completed wizard attempts")
        guard try String(contentsOfFile:space.root+"/README.md",encoding:.utf8) == guide else { throw Failure("Guide differs from preview.") }
        guard let view = await researchReady(space) else { throw Failure("Missing workspace guide.") }
        try await check(view,"""
            (() => {
                const main = document.getElementById('doc-frame')?.contentDocument?.querySelector('main');
                return main?.querySelector('pre')?.textContent.includes('WORKFLOW.md') &&
                    main.innerText.includes('관측 비교') && !main.innerText.includes('**＋') &&
                    !!Array.from(main.querySelectorAll('strong')).find(item => item.textContent === '＋ 버튼');
            })()
            """)
        try await check(view,"""
            (() => {
                const page=document.getElementById('chat-frame')?.contentDocument;
                return page?.querySelector('.project-invite')?.innerText.includes('첫 프로젝트') &&
                    page.querySelectorAll('.newchat').length===2 && !page.querySelector('.chat-row') &&
                    !document.querySelector('#split.closed');
            })()
            """)
        if previews { try await snapshot(view,"research-guide-ko") }
        _ = try await view.evaluateJavaScript("document.getElementById('chat-frame').contentDocument.querySelector('.newchat[href^=\"/__mdview/chat\"]').click()")
        try await check(view,"""
            (() => {
                const page=document.getElementById('chat-frame')?.contentDocument;
                return page?.getElementById('chat-input')?.value === '' && !page.getElementById('interview-setup') &&
                       !page.querySelector('.msg.user') && !!page.getElementById('meter');
            })()
            """)
        print("PASS: guided + opens a blank regular chat with no automatic send")
        print("PASS: Korean research README preview matches the rendered workspace guide")
    }

    // WKWebView renders out of process. Composite its own snapshot into its actual
    // bounds inside this offscreen window without requesting desktop access.
    private func captureInterview(_ panel:NSWindow,_ web:WKWebView,_ name:String) async throws {
        try await Task.sleep(for:.milliseconds(260))
        let snapshot = try await web.takeSnapshot(configuration:nil)
        panel.displayIfNeeded()
        guard let host = panel.contentView, let bitmap = host.bitmapImageRepForCachingDisplay(in:host.bounds)
        else { throw Failure("Missing interview preview.") }
        host.cacheDisplay(in:host.bounds,to:bitmap)
        var rect = web.convert(web.bounds,to:host)
        if host.isFlipped { rect.origin.y = host.bounds.height-rect.maxY }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)
        snapshot.draw(in:rect)
        NSGraphicsContext.restoreGraphicsState()
        try bitmap.representation(using:.png,properties:[:])?.write(to:output.appendingPathComponent(name+".png"),options:.atomic)
    }

    private func checkSetup(_ root:URL) async throws {
        guard SetupStep.startup(language:"",complete:false) == .language,
              SetupStep.startup(language:"ko",complete:false) == .assistants,
              SetupStep.startup(language:"en",complete:true) == nil,
              WorkspaceKind.allCases == [.empty,.standard,.design]
        else { throw Failure("Unexpected setup routing.") }
        try await model.chooseLanguage("ko")
        panel("language-test",title:L("Research Setup")+" — Save",width:400,height:200) { EmptyView() }
        guard panels["language-test"]?.title == "연구 환경 설정 — Save" else { throw Failure("Incorrect localized title.") }
        let menu = NSApp.mainMenu?.items.flatMap { $0.submenu?.items ?? [] } ?? []
        guard let item = menu.first(where:{$0.action == #selector(welcome(_:))}),
              item.title == "홈", item.keyEquivalent == "n", item.keyEquivalentModifierMask == [.command,.shift],
              menu.first(where:{$0.action == #selector(newDocument(_:))})?.keyEquivalent == ""
        else { throw Failure("Incorrect shortcut for Welcome.") }
        var draft = SetupDraft(step:.language)
        draft.advance()
        draft.advance()
        guard draft.step == .folder, !draft.canContinue else { throw Failure("Missing setup step.") }
        draft.name="시험 폴더"
        draft.parent=root.path
        try await draft.checkFolder()
        draft.advance()
        draft.kind = .design
        draft.advance()
        draft.back()
        guard draft.step == .template,draft.kind == .design,!FileManager.default.fileExists(atPath:draft.destination)
        else { throw Failure("Preview must not write workspace files.") }
        draft.advance()
        draft.github=true; draft.git=true
        draft.repo=draft.name
        guard !draft.canContinue else { throw Failure("Invalid remote name.") }
        draft.repo=draft.suggestedRepo
        guard draft.repo == "my-workspace", draft.canContinue else { throw Failure("Missing remote suggestion.") }
        draft.github=false; draft.git=false
        let space = try await draft.create()
        try await draft.configureGit(space)
        try await model.completeSetup()
        try await model.refresh()
        let interview = try await Backend.call("interview")
        guard model.language == "ko", model.setupComplete,
              (interview["prompt"] as? String)?.contains("한 번에 한 가지") == true,
              try FileManager.default.contentsOfDirectory(atPath:space.root).isEmpty
        else { throw Failure("Setup state did not persist.") }
        try await model.chooseLanguage("en")
        guard panels["language-test"]?.title == "Research Setup — Save" else { throw Failure("A window title did not change languages.") }
        panels["language-test"]?.close()
        print("PASS: language selection, setup routing, Welcome shortcut, folder preview, interview and preferences")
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

    // Load only our own bundled plug-in, without modifying the user's pinned apps.
    private func checkAppIcon() throws {
        let app = Bundle.main
        let dock = NSApp.dockTile
        guard AppLogo.artwork?.isValid == true, let running = dock.contentView as? NSImageView,
              let finder = app.object(forInfoDictionaryKey:"CFBundleIconFile") as? String,
              NSImage(contentsOf:Backend.resources.appendingPathComponent(finder))?.isValid == true,
              let name = app.object(forInfoDictionaryKey:"NSDockTilePlugIn") as? String,
              name == "mdview.docktileplugin",
              let url = app.builtInPlugInsURL?.appendingPathComponent(name),
              let plugin = Bundle(url:url), plugin.bundleIdentifier == "org.mdview.workspace.docktile",
              let resource = plugin.url(forResource:"RunningIcon",withExtension:"png"),
              try Data(contentsOf:resource) == Data(contentsOf:Backend.resources.appendingPathComponent("RunningIcon.png")),
              let principal = plugin.principalClass as? NSObject.Type,
              let instance = principal.init() as? NSDockTilePlugIn
        else { throw Failure("The Finder icon, running icon or Dock plug-in is missing.") }

        func render(_ view:NSImageView) throws -> NSBitmapImageRep {
            guard view.image?.isValid == true, !view.bounds.isEmpty,
                  view.imageScaling == .scaleProportionallyUpOrDown,
                  let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:512,pixelsHigh:512,
                      bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,
                      bytesPerRow:0,bitsPerPixel:0)
            else { throw Failure("Invalid Dock image view.") }
            // NSImageView may draw in its subviews or layer. Capture the composed view.
            view.layoutSubtreeIfNeeded()
            bitmap.size = view.bounds.size
            view.cacheDisplay(in:view.bounds,to:bitmap)
            return bitmap
        }
        let preview = try render(running)
        defer {
            instance.setDockTile(nil)
            dock.contentView = running
            dock.display()
        }
        instance.setDockTile(dock)
        guard let pinned = dock.contentView as? NSImageView, pinned !== running,
              let data = preview.representation(using:.png,properties:[:]),
              try render(pinned).representation(using:.png,properties:[:]) == data
        else { throw Failure("The plug-in and app rendered different Dock tiles.") }
        if CommandLine.arguments.contains("--render-previews") {
            try data.write(to:output.appendingPathComponent("dock.png"))
            let icon = NSWorkspace.shared.icon(forFile:app.bundlePath)
            guard let finderBitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:512,pixelsHigh:512,
                  bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,
                  bytesPerRow:0,bitsPerPixel:0), let context = NSGraphicsContext(bitmapImageRep:finderBitmap)
            else { throw Failure("Missing Finder icon preview.") }
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = context
            icon.draw(in:NSRect(x:0,y:0,width:512,height:512),from:.zero,operation:.copy,fraction:1)
            NSGraphicsContext.restoreGraphicsState()
            try finderBitmap.representation(using:.png,properties:[:])?.write(to:output.appendingPathComponent("finder.png"))
        }
        // Above the purple body, both protrusions should have clear space between them.
        func alpha(_ x:Int, _ y:Int) -> CGFloat {
            preview.colorAt(x:x, y:y)?.alphaComponent ?? -1
        }
        guard alpha(126,36) > 0.9, alpha(420,36) > 0.9, (0...0.08).contains(alpha(256,36)),
              alpha(256,451) > 0.9, (0...0.08).contains(alpha(256,474)),
              (0...0.08).contains(alpha(420,12)) else {
            throw Failure("Check the Dock icon's curl, antenna, page edge and transparent margins.")
        }
        print("PASS: Finder resource, matching running and plug-in Dock tiles, curl, antenna and page")
    }

    // Render this test process's SwiftUI views offscreen. Never capture the desktop.
    private var output:URL {
        URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
            .appendingPathComponent(".build/previews")
    }
    private func snapshot(_ webView:WKWebView,_ name:String) async throws {
        try await Task.sleep(for:.milliseconds(700))
        let config = WKSnapshotConfiguration()
        config.snapshotWidth = name == "pdf" ? 550 : (name == "find-ko" || name.hasPrefix("guide")) ? 1280 : 880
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
        try await draw("language",720,600){ SetupWizard(model:model,draft:SetupDraft(step:.language)) }
        for code in ["ko","en"] {
            try await model.chooseLanguage(code)
            let suffix = code == "ko" ? "-ko" : ""
            try await draw("welcome"+suffix,780,600){ Welcome(model:model) }
            // Simulated account names are deliberately confined to the screenshot model.
            let demo = Model()
            demo.language = code
            demo.setupComplete = true
            demo.recent = (code == "ko" ? ["나의 연구","실험 노트","개인 문서"] : ["My Research","Lab Notes","Writing"]).enumerated().map { index, name in
                Workspace(["id":"sample-\(index)","root":"/Documents/" + name])!
            }
            for tool in ["codex","claude","gh","git"] {
                demo.tools[tool] = ["enabled":true,"path":"/example/" + tool]
                demo.accounts[tool] = tool == "gh" ? "example" : tool + "@example.org"
            }
            try await draw("welcome-connected"+suffix,780,600){ Welcome(model:demo) }
            let original = NSApp.appearance
            NSApp.appearance = NSAppearance(named:.aqua)
            try await draw("welcome-light"+suffix,780,600){ Welcome(model:demo) }
            NSApp.appearance = original
            try await draw("general"+suffix,840,590){ SettingsView(model:model,selection:"General") }
            try await draw("about"+suffix,840,590){ SettingsView(model:model,selection:"About") }
            for step in SetupStep.allCases where step != .language {
                var draft=SetupDraft(step:step)
                draft.name = code == "ko" ? "나의 연구" : "My Research"
                try await draw("step-\(step.rawValue)"+suffix,720,600){ SetupWizard(model:model,draft:draft) }
            }
            let fixture = Workspace(["root":"/Documents/Notes","id":String(repeating:"a",count:32),"trusted":true])!
            try await draw("interview"+suffix,740,620){ Interview(model:model,space:fixture) }
            var privateRepo = SetupDraft(step:.history)
            privateRepo.name = code == "ko" ? "나의 연구" : "My Research"
            privateRepo.git = true
            privateRepo.github = true
            privateRepo.repo = privateRepo.suggestedRepo
            privateRepo.kind = .design
            try await draw("github-connected"+suffix,720,600){ SetupWizard(model:demo,draft:privateRepo) }
            try await draw("research"+suffix,840,590){ SettingsView(model:model,selection:"Research") }
        }
        try await draw("new-research",640,585){ NewWorkspace(model:model,clone:false,research:true) }
        try await draw("default-structure",820,650){
            LayoutEditor(model:model,space:nil,text:model.builtin,saveAsDefault:true)
        }
        try await draw("settings",840,590){ SettingsView(model:model,selection:"Research") }
        try await draw("assistants",840,590){ SettingsView(model:model,selection:"AI Assistants") }
    }
}
