import SwiftUI
import AppKit

extension Model {
    func installed(_ tool:String) -> Bool { !(tools[tool]?["path"] as? String ?? "").isEmpty }

    func checkAccounts(_ names:[String]) {
        guard !Backend.smoke else { return }
        for name in names where providerEnabled(name) && loginWatch[name] == nil && !tasks.contains(name) {
            tool(name,action:"refresh")
        }
    }

    func connect(_ name:String) {
        tool(name,action:installed(name) ? "connect" : "install",guide:true)
    }

    func cancelWatch(_ name:String) {
        loginWatch.removeValue(forKey:name)?.cancel()
        statuses[name] = L("Automatic checks paused. Close Terminal to cancel there, or connect after signing in.")
    }

    private func watchTerminal(_ name: String, attempt: String, signingIn: Bool) {
        let result = Backend.support.appendingPathComponent("tools/" + name + ".result")
        loginWatch[name] = Task { [weak self] in
            for _ in 0..<300 {
                do { try await Task.sleep(for:.seconds(1)) } catch { return }
                guard let self, !Task.isCancelled else { return }
                if let line = try? String(contentsOf:result,encoding:.utf8),
                   line.hasPrefix(attempt + " "), line.hasSuffix("\n") {
                    self.loginWatch[name] = nil
                    if line != attempt + " 0\n" {
                        self.statuses[name] = L("The CLI did not finish. Check Terminal and try again.")
                    } else if signingIn {
                        self.tool(name,action:"connect")
                    } else {
                        self.statuses[name] = L("Signed out.")
                    }
                    return
                }
            }
            self?.loginWatch[name] = nil
            self?.statuses[name] = L("Check Terminal. Click Connect to verify your sign-in.")
        }
    }

    func configure(_ key: String, _ value: String) {
        run {
            _ = try await Backend.call("configure",["values":[key:value]])
            try await self.refresh()
        }
    }

    func tool(_ name:String, action:String, path:String = "", guide:Bool = false) {
        guard !tasks.contains(name), loginWatch[name] == nil else { return }
        let title = AccountCard.name(name)
        let isAuth = ["login","logout","switch"].contains(action)
        if action == "install" && !confirm(L("Install {0}?",title),
            name == "git" ? L("Start Apple’s Command Line Tools installer to get Git. Come back here and check again when it finishes.") :
                L("Download the official command-line app into MDView’s tools folder and verify it. The provider’s terms apply."),
            "Install") { return }
        if action == "logout" && !confirm(L("Log out of {0}?",title),
            L("This signs out the shared CLI and can affect other apps. Use Disconnect in Settings to keep your login."),"Log Out") { return }
        if action == "switch" && !confirm(L("Switch {0} accounts?",title),
            L("Finish active chats first. The official CLI will log out, then ask you to sign in again. This also affects other apps using this login. If you cancel, you may stay signed out."),
            "Switch Account") { return }
        if action == "login" && !confirm(L("Sign in to {0}?",title),
            L("Continue in Terminal and your browser. MDView never asks for your password. This can change the account used by other apps sharing this CLI."),"Sign In") { return }
        if action != "refresh" { accounts[name] = nil }
        statuses[name] = action == "install" ? L("Installing {0}… You can continue setup while it downloads.",title) : nil
        tasks.insert(name)
        Task {
            var next:String?
            defer {
                self.tasks.remove(name)
                if let next { self.tool(name,action:next,guide:guide) }
            }
            do {
                let result = try await Backend.call("tool",["tool":name,"action":action,"path":path])
                if action == "connect" || action == "refresh" {
                    let enabled = result["enabled"] as? Bool == true
                    if enabled {
                        self.accounts[name] = result["account"] as? String ?? ""
                        self.statuses[name] = result["version"] as? String
                        if action == "refresh" { return }
                    } else {
                        self.statuses[name] = L("Sign in to continue.")
                        if guide { next = "login" }
                    }
                } else if isAuth, let attempt = result["attempt"] as? String {
                    self.statuses[name] = action == "logout" ? L("Finish signing out in Terminal.") : L("Finish signing in through Terminal and your browser.")
                    self.watchTerminal(name,attempt:attempt,signingIn:action != "logout")
                } else if action == "install" {
                    self.statuses[name] = name == "git" ? L("Finish installation, then check again.") : L("Installed. Click Connect to check your login.")
                    if guide && name != "git" { next = "connect" }
                }
                try await self.refresh()
                self.app?.refreshConnections()
            } catch {
                self.accounts[name] = nil
                self.statuses[name] = action == "refresh" ? L("Could not verify the account. Try again.") : L(error.localizedDescription)
                try? await self.refresh()
                if action != "refresh" {
                    self.app?.refreshConnections()
                    self.report(error)
                }
            }
        }
    }
}

/// Account identity stays in memory. No account names or credentials are stored by the view.
struct AccountCard: View {
    @ObservedObject var model:Model
    let tool:String
    @Environment(\.colorScheme) var scheme

    static func name(_ id:String) -> String {
        ["claude":"Claude Code","codex":"OpenAI Codex","gh":"GitHub","git":"Git"][id] ?? id
    }

    // Read the installed app's Finder icon without launching the app or its CLI.
    // With no desktop app, the service name and a system symbol stay available offline.
    private static let installedIcons:[String:NSImage] = {
        guard !Backend.smoke else { return [:] }
        return ["claude":"com.anthropic.claudefordesktop"].compactMapValues { identifier in
            guard let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier:identifier) else { return nil }
            return NSWorkspace.shared.icon(forFile:url.path)
        }
    }()

    @ViewBuilder var mark: some View {
        let file = tool == "claude" ? "Claude" : scheme == .dark ? "BlossomWhite" : "BlossomBlack"
        let directory = tool == "codex" ? "frontend/vendor/" : "frontend/marks/"
        if tool != "gh", let image = NSImage(contentsOf:Backend.resources.appendingPathComponent(directory + file + ".png")) {
            Image(nsImage:image).resizable().scaledToFit()
                .frame(width:tool == "claude" ? 31:46,height:46).accessibilityHidden(true)
        } else if let image = Self.installedIcons[tool] {
            Image(nsImage:image).resizable().scaledToFit().frame(width:40,height:40).accessibilityHidden(true)
        } else {
            Image(systemName:tool == "gh" ? "point.3.connected.trianglepath.dotted" : "bubble.left.and.text.bubble.right")
                .font(.title).foregroundStyle(.secondary).accessibilityHidden(true)
        }
    }

    var detail:String {
        if model.tasks.contains(tool) { return model.statuses[tool] ?? L("Checking connection…") }
        if model.loginWatch[tool] != nil { return model.statuses[tool] ?? "" }
        if model.providerEnabled(tool) {
            if let account = model.accounts[tool] {
                return account.isEmpty ? L("Connected · Account name unavailable") : account
            }
            return model.statuses[tool] ?? L("Checking account…")
        }
        if let status = model.statuses[tool] { return status }
        return model.installed(tool) ? L("Not connected") : L("Connect to install the official tool.")
    }

    var body:some View {
        HStack(spacing:12) {
            mark.frame(width:46,height:46)
            VStack(alignment:.leading,spacing:4) {
                HStack(spacing:6) {
                    Text(Self.name(tool)).font(.headline)
                    if model.providerEnabled(tool) && model.accounts[tool] != nil {
                        Image(systemName:"checkmark.circle.fill").foregroundStyle(.green)
                            .accessibilityLabel(L("Connected"))
                    }
                }
                Text(detail).font(.callout).foregroundStyle(.secondary).lineLimit(2)
                    .truncationMode(.middle).help(detail).textSelection(.enabled)
            }.frame(maxWidth:.infinity,alignment:.leading)
            if model.tasks.contains(tool) {
                ProgressView().controlSize(.small)
            } else if model.loginWatch[tool] != nil {
                Button(L("Stop Waiting")) { model.cancelWatch(tool) }
            } else if model.providerEnabled(tool) {
                if model.accounts[tool] == nil {
                    Button(L("Retry")) { model.tool(tool,action:"refresh") }
                }
                if tool != "gh" {
                    Button(L("Switch Account")) { model.tool(tool,action:"switch") }
                }
                Button(L("Log Out")) { model.tool(tool,action:"logout") }
            } else {
                Button(L("Connect")) { model.connect(tool) }
            }
        }.padding(.horizontal,14).frame(minHeight:68).background(.background,in:RoundedRectangle(cornerRadius:12))
            .overlay(RoundedRectangle(cornerRadius:12).stroke(.quaternary))
    }
}
