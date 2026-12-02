import Cocoa

final class AppDelegate: NSObject, NSApplicationDelegate, NSTextFieldDelegate {
    var window: NSWindow!
    let host = NSTextField(string: "")
    let port = NSTextField(string: "3389")
    let user = NSTextField(string: "")
    let resolution = NSPopUpButton(frame: .zero, pullsDown: false)
    private let resolutions = [("1920 × 1080", "1920x1080"),
                               ("1600 × 900", "1600x900"),
                               ("1280 × 720", "1280x720")]
    let sharedFolderLabel = NSTextField(labelWithString: "未共享文件夹")
    var sharedFolderURL: URL?
    var clients = [Process]()

    private let defaults = UserDefaults.standard
    private let hostKey = "lastHost"
    private let portKey = "lastPort"
    private let userKey = "lastUser"
    private let sharedFolderKey = "lastSharedFolder"

    func applicationDidFinishLaunching(_ notification: Notification) {
        host.stringValue = defaults.string(forKey: hostKey) ?? ""
        port.stringValue = defaults.string(forKey: portKey) ?? "3389"
        user.stringValue = defaults.string(forKey: userKey) ?? ""
        [host, port, user].forEach { $0.delegate = self }
        if let path = defaults.string(forKey: sharedFolderKey), !path.isEmpty {
            sharedFolderURL = URL(fileURLWithPath: path, isDirectory: true)
            updateSharedFolderLabel()
        }
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 480, height: 410), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        if let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String, !version.isEmpty {
            window.title = "远程桌面 \(version)"
        } else {
            window.title = "远程桌面"
        }
        window.center()
        let content = window.contentView!
        func label(_ title: String, _ x: Int, _ y: Int, _ w: Int) {
            let field = NSTextField(labelWithString: title)
            field.frame = NSRect(x: CGFloat(x), y: CGFloat(y), width: CGFloat(w), height: 22)
            content.addSubview(field)
        }
        label("Windows 计算机", 30, 358, 130)
        label("IP 地址或主机名", 30, 314, 130)
        label("端口", 30, 274, 130)
        label("用户名（可选）", 30, 234, 130)
        host.frame = NSRect(x: 170, y: 311, width: 275, height: 25)
        host.placeholderString = "例如 192.168.1.10"
        port.frame = NSRect(x: 170, y: 271, width: 100, height: 25)
        user.frame = NSRect(x: 170, y: 231, width: 275, height: 25)
        label("远程分辨率", 30, 194, 130)
        resolution.frame = NSRect(x: 170, y: 190, width: 190, height: 28)
        resolution.addItems(withTitles: resolutions.map { $0.0 })
        resolution.selectItem(at: 0)
        content.addSubview(resolution)
        [host, port, user].forEach { content.addSubview($0) }
        label("共享文件夹（可选）", 30, 155, 145)
        let chooseFolder = NSButton(title: "选择…", target: self, action: #selector(chooseSharedFolder))
        chooseFolder.frame = NSRect(x: 170, y: 151, width: 90, height: 28)
        content.addSubview(chooseFolder)
        let clearFolder = NSButton(title: "取消共享", target: self, action: #selector(clearSharedFolder))
        clearFolder.frame = NSRect(x: 265, y: 151, width: 100, height: 28)
        content.addSubview(clearFolder)
        sharedFolderLabel.frame = NSRect(x: 30, y: 120, width: 415, height: 22)
        sharedFolderLabel.lineBreakMode = .byTruncatingMiddle
        content.addSubview(sharedFolderLabel)
        label("远程 Windows 可以读取和修改所选文件夹中的文件。", 30, 92, 425)
        let connect = NSButton(title: "连接", target: self, action: #selector(connectClicked))
        connect.frame = NSRect(x: 340, y: 30, width: 105, height: 32)
        connect.keyEquivalent = "\r"
        content.addSubview(connect)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func controlTextDidChange(_ notification: Notification) {
        guard let field = notification.object as? NSTextField else { return }
        let value = field.currentEditor()?.string ?? field.stringValue
        if field === host { defaults.set(value, forKey: hostKey) }
        else if field === port { defaults.set(value, forKey: portKey) }
        else if field === user { defaults.set(value, forKey: userKey) }
    }

    private func updateSharedFolderLabel() {
        guard let folder = sharedFolderURL else {
            sharedFolderLabel.stringValue = "未共享文件夹"
            sharedFolderLabel.toolTip = nil
            return
        }
        var isDirectory: ObjCBool = false
        let exists = FileManager.default.fileExists(atPath: folder.path, isDirectory: &isDirectory) && isDirectory.boolValue
        sharedFolderLabel.stringValue = exists ? "共享：\(folder.path)" : "共享文件夹不可用，请重新选择：\(folder.path)"
        sharedFolderLabel.toolTip = folder.path
    }

    @objc func chooseSharedFolder() {
        let panel = NSOpenPanel()
        panel.title = "选择要共享到远程 Windows 的文件夹"
        panel.message = "远程计算机可读取和修改此文件夹中的文件。"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return }
        guard !url.path.contains(",") else {
            alert("文件夹路径不能包含逗号，请选择其他文件夹。")
            return
        }
        sharedFolderURL = url
        defaults.set(url.path, forKey: sharedFolderKey)
        updateSharedFolderLabel()
    }

    @objc func clearSharedFolder() {
        sharedFolderURL = nil
        defaults.removeObject(forKey: sharedFolderKey)
        updateSharedFolderLabel()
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
        let selectedResolution = resolution.indexOfSelectedItem
        let desktopSize = resolutions.indices.contains(selectedResolution)
            ? resolutions[selectedResolution].1 : resolutions[0].1
        var args = ["/v:\(destination):\(portNumber)", "/size:\(desktopSize)", "+smart-sizing"]
        if !username.isEmpty { args.append("/u:\(username)") }
        if let folder = sharedFolderURL {
            var isDirectory: ObjCBool = false
            guard FileManager.default.fileExists(atPath: folder.path, isDirectory: &isDirectory), isDirectory.boolValue else {
                alert("共享文件夹不存在，请重新选择。")
                return
            }
            args.append("/drive:MacShare,\(folder.path)")
        }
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
