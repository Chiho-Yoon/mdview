import AppKit
import UserNotifications
import WebKit

extension Viewer {
    func requestNotifications() {
        guard UserDefaults.standard.bool(forKey:"alerts") else { return }
        Task { _ = try? await UNUserNotificationCenter.current().requestAuthorization(options:[.alert,.sound]) }
    }

    @objc func testNotification(_ sender: Any?) {
        Task { await present(ChatAlert(title:"mdview",body:L("Notifications are working."),chat:""),space:current) }
    }

    func present(_ alert: ChatAlert, space: Workspace?) async {
        guard UserDefaults.standard.bool(forKey:"alerts"), !testing else { return }
        let center = UNUserNotificationCenter.current()
        if alert.chat.isEmpty { _ = try? await center.requestAuthorization(options:[.alert,.sound]) }
        let settings = await center.notificationSettings()
        guard settings.authorizationStatus == .authorized else {
            if alert.chat.isEmpty { model.report(Failure("Allow notifications for mdview in System Settings.")) }
            else { NSApp.requestUserAttention(.informationalRequest) }
            return
        }
        let content = UNMutableNotificationContent()
        content.title = alert.title
        content.subtitle = space?.title ?? ""
        content.body = alert.body
        content.userInfo = ["chat":alert.chat,"workspace":space?.id ?? ""]
        if !alert.chat.isEmpty { content.categoryIdentifier = Self.chatCategory.identifier }
        if UserDefaults.standard.bool(forKey:"sound") {
            content.sound = UserDefaults.standard.string(forKey:"alertTone") == "System" ? .default :
                UNNotificationSound(named:UNNotificationSoundName(rawValue:"Bubble.wav"))
        }
        do { try await center.add(UNNotificationRequest(identifier:UUID().uuidString,content:content,trigger:nil)) }
        catch { NSApp.requestUserAttention(.informationalRequest) }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
        willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner,.sound]
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse) async {
        let info = response.notification.request.content.userInfo
        guard let chat = info["chat"] as? String, let wid = info["workspace"] as? String else { return }
        let action = response.actionIdentifier
        if [UNNotificationDefaultActionIdentifier,"mdview.current","mdview.new"].contains(action) {
            await route(wid, chat:chat, newWindow:action == "mdview.new")
        }
    }

    func route(_ id: String, chat: String, newWindow: Bool) async {
        try? await model.refresh()
        guard let space = model.recent.first(where: { $0.id == id }),
              let path = URLComponents(string:chat), path.scheme == nil, path.host == nil,
              path.path == "/__mdview/chat", let item = path.queryItems?.first(where: { $0.name == "sid" }),
              let sid = item.value, UUID(uuidString:sid) != nil else { return }
        let matches = windows.filter { contexts[$0]?.space.id == id }
        let window = matches.first(where: { $0 === lastActive }) ?? matches.last
        if !testing { NSApp.activate(ignoringOtherApps:true) }
        if !newWindow, interviewViews[id]?.sid == sid, let panel = panels["interview"+id] {
            if !testing { panel.makeKeyAndOrderFront(nil) }
            return
        }
        if !newWindow, let window, let view = window.contentView as? WKWebView, view.url?.path == "/__mdview/split" {
            if !testing { window.makeKeyAndOrderFront(nil) }
            do {
                _ = try await view.callAsyncJavaScript("return window.mdviewOpenChat(chat)",
                    arguments:["chat":chat],in:nil,contentWorld:.page)
            } catch { model.report(error) }
        } else {
            open(space,chat:chat)
        }
    }
}
