import Cocoa

final class AppDelegate: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    let host = NSTextField(string: "")
    let port = NSTextField(string: "3389")
    let user = NSTextField(string: "")
    let fullScreen = NSButton(checkboxWithTitle: "全屏", target: nil, action: nil)
    var clients = [Process]()

    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 480, height: 300), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "远程桌面"
        window.center()
        let content = window.contentView!
        func label(_ title: String, _ x: Int, _ y: Int, _ w: Int) {
            let field = NSTextField(labelWithString: title)
            field.frame = NSRect(x: CGFloat(x), y: CGFloat(y), width: CGFloat(w), height: 22)
            content.addSubview(field)
        }
        label("Windows 计算机", 30, 248, 130)
        label("IP 地址或主机名", 30, 204, 130)
        label("端口", 30, 164, 130)
        label("用户名（可选）", 30, 124, 130)
        host.frame = NSRect(x: 170, y: 201, width: 275, height: 25)
        host.placeholderString = "例如 192.168.1.10"
        port.frame = NSRect(x: 170, y: 161, width: 100, height: 25)
        user.frame = NSRect(x: 170, y: 121, width: 275, height: 25)
        fullScreen.frame = NSRect(x: 170, y: 82, width: 100, height: 24)
        [host, port, user, fullScreen].forEach { content.addSubview($0) }
        let connect = NSButton(title: "连接", target: self, action: #selector(connectClicked))
        connect.frame = NSRect(x: 340, y: 30, width: 105, height: 32)
        connect.keyEquivalent = "\r"
        content.addSubview(connect)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func connectClicked() {
        let address = host.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let username = user.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !address.isEmpty, !address.contains(where: { $0.isWhitespace || $0.isNewline }),
              let portNumber = Int(port.stringValue), (1...65535).contains(portNumber) else {
            alert("请输入有效的计算机地址和 1 到 65535 之间的端口。")
            return
        }
        guard let resources = Bundle.main.resourceURL else { alert("无法找到程序资源。\n请重新安装。") ; return }
        let executable = resources.appendingPathComponent("MacFreeRDP.app/Contents/MacOS/MacFreeRDP")
        guard FileManager.default.isExecutableFile(atPath: executable.path) else { alert("未找到远程桌面组件，请重新安装。") ; return }
        let destination = address.contains(":") && !address.hasPrefix("[") ? "[\(address)]" : address
        var args = ["/v:\(destination):\(portNumber)"]
        if !username.isEmpty { args.append("/u:\(username)") }
        if fullScreen.state == .on { args.append("/f") }
        let process = Process()
        process.executableURL = executable
        process.arguments = args
        process.terminationHandler = { [weak self] process in
            DispatchQueue.main.async { self?.clients.removeAll { $0 === process } }
        }
        do {
            try process.run()
            clients.append(process)
        } catch {
            alert("无法启动远程桌面组件：\(error.localizedDescription)")
        }
    }
    func alert(_ text: String) {
        let dialog = NSAlert()
        dialog.messageText = text
        dialog.runModal()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
