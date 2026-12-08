// Claudeterm.app: a native macOS window with a built-in terminal engine (SwiftTerm)
// that hosts the claudeterm TUI. No other terminal needed.

import AppKit
import SwiftTerm

// MARK: - Settings

enum Prefs {
    static let d = UserDefaults.standard
    static var fontSize: CGFloat {
        get { let v = d.double(forKey: "fontSize"); return v > 0 ? CGFloat(v) : 14 }
        set { d.set(Double(newValue), forKey: "fontSize") }
    }
    static var lastFolder: String {
        get { d.string(forKey: "lastFolder") ?? NSHomeDirectory() }
        set { d.set(newValue, forKey: "lastFolder") }
    }
}

let background = NSColor(srgbRed: 0x1F / 255, green: 0x1E / 255, blue: 0x1D / 255, alpha: 1)
let foreground = NSColor(srgbRed: 0xF0 / 255, green: 0xEE / 255, blue: 0xE6 / 255, alpha: 1)
let coral = NSColor(srgbRed: 0xD9 / 255, green: 0x77 / 255, blue: 0x57 / 255, alpha: 1)

func terminalFont(_ size: CGFloat) -> NSFont {
    for name in ["SFMono-Regular", "SF Mono", "JetBrainsMono-Regular", "Menlo-Regular"] {
        if let f = NSFont(name: name, size: size) { return f }
    }
    return NSFont.monospacedSystemFont(ofSize: size, weight: .regular)
}

/// The command each window runs. A login shell gives us the user's PATH
/// (GUI apps don't inherit it), so `claudeterm` and `claude` are found.
func shellQuote(_ s: String) -> String { "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }

func launchScript(folder: String, args: [String] = []) -> String {
    let q = shellQuote(folder)
    let a = args.map(shellQuote).joined(separator: " ")
    return """
    cd \(q) 2>/dev/null || cd ~
    if command -v claudeterm >/dev/null 2>&1; then exec claudeterm \(a)
    elif [ -x "$HOME/.local/bin/claudeterm" ]; then exec "$HOME/.local/bin/claudeterm" \(a)
    else
      printf '\\n  \\033[38;2;217;119;87m✻ claudeterm is not installed yet.\\033[0m\\n\\n'
      printf '  Run ./install.sh from the claudeterm folder you downloaded, then open a new window (⌘N).\\n\\n'
      printf '  Dropping you into a shell for now.\\n\\n'
      exec "${SHELL:-/bin/zsh}" -l
    fi
    """
}

// MARK: - Window

final class TermWindowController: NSWindowController, NSWindowDelegate, LocalProcessTerminalViewDelegate {
    let term: LocalProcessTerminalView
    let folder: String
    let args: [String]
    weak var app: AppDelegate?

    var isCloud: Bool { args.first == "--cloud" }

    init(folder: String, app: AppDelegate, args: [String] = []) {
        self.folder = folder
        self.args = args
        self.app = app
        let rect = NSRect(x: 0, y: 0, width: 1240, height: 820)
        term = LocalProcessTerminalView(frame: rect)
        let window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered, defer: false)
        window.backgroundColor = background
        window.appearance = NSAppearance(named: .darkAqua)
        window.tabbingMode = .preferred
        window.tabbingIdentifier = "claudeterm"
        window.minSize = NSSize(width: 640, height: 400)
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.delegate = self

        // A standard title bar: AppKit lays the terminal out below the title and tab bars.
        let container = NSView(frame: rect)
        container.wantsLayer = true
        container.layer?.backgroundColor = background.cgColor
        term.translatesAutoresizingMaskIntoConstraints = false
        container.addSubview(term)
        NSLayoutConstraint.activate([
            term.leadingAnchor.constraint(equalTo: container.leadingAnchor, constant: 6),
            term.trailingAnchor.constraint(equalTo: container.trailingAnchor, constant: -6),
            term.topAnchor.constraint(equalTo: container.topAnchor, constant: 4),
            term.bottomAnchor.constraint(equalTo: container.bottomAnchor, constant: -6),
        ])
        window.contentView = container

        term.font = terminalFont(Prefs.fontSize)
        term.nativeBackgroundColor = background
        term.nativeForegroundColor = foreground
        term.caretColor = coral
        term.optionAsMetaKey = true
        term.processDelegate = self

        setTitle(nil)
        window.setFrameAutosaveName("claudeterm-main")
        if window.frame.width < 700 { window.center() }

        var env = Terminal.getEnvironmentVariables(termName: "xterm-256color")
        env.append("COLORTERM=truecolor")
        env.append("TERM_PROGRAM=Claudeterm")
        env.append("CLAUDETERM_APP=1")
        env.append("LANG=en_US.UTF-8")
        let shell = ProcessInfo.processInfo.environment["SHELL"] ?? "/bin/zsh"
        term.startProcess(executable: shell, args: ["-l", "-c", launchScript(folder: folder, args: args)],
                          environment: env, execName: nil, currentDirectory: folder)
    }

    required init?(coder: NSCoder) { fatalError() }

    func setTitle(_ extra: String?) {
        let name = (folder as NSString).lastPathComponent
        let badge = isCloud ? "☁ cloud" : "✻ claudeterm"
        window?.title = extra.map { "\(name) — \($0)" } ?? "\(badge) — \(name)"
        window?.representedURL = URL(fileURLWithPath: folder)
    }

    func applyFontSize() { term.font = terminalFont(Prefs.fontSize) }

    // LocalProcessTerminalViewDelegate
    func sizeChanged(source: LocalProcessTerminalView, newCols: Int, newRows: Int) {}
    func setTerminalTitle(source: LocalProcessTerminalView, title: String) {
        setTitle(title.isEmpty ? nil : title)
    }
    func hostCurrentDirectoryUpdate(source: TerminalView, directory: String?) {}
    func processTerminated(source: TerminalView, exitCode: Int32?) {
        DispatchQueue.main.async { self.window?.close() }
    }

    func windowWillClose(_ notification: Notification) {
        app?.forget(self)
    }

    func windowDidBecomeKey(_ notification: Notification) {
        window?.makeFirstResponder(term)
    }
}

// MARK: - App

final class AppDelegate: NSObject, NSApplicationDelegate {
    var controllers: [TermWindowController] = []
    var openedFromFiles = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        NSApp.setActivationPolicy(.regular)
        DispatchQueue.main.async {
            if !self.openedFromFiles && self.controllers.isEmpty {
                self.open(folder: Prefs.lastFolder)
            }
            NSApp.activate(ignoringOtherApps: true)
        }
    }

    // Drag a folder onto the Dock icon, or `open -a Claudeterm ~/project`.
    // claudeterm itself opens cloud windows with claudeterm://cloud?folder=<path>[&session=<id>].
    func application(_ sender: NSApplication, open urls: [URL]) {
        openedFromFiles = true
        for url in urls {
            if url.scheme == "claudeterm" {
                #if !STABLE
                openCloud(url)
                #endif
                continue
            }
            var isDir: ObjCBool = false
            let path = url.path
            if FileManager.default.fileExists(atPath: path, isDirectory: &isDir) {
                open(folder: isDir.boolValue ? path : url.deletingLastPathComponent().path)
            }
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { open(folder: Prefs.lastFolder) }
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    /// Only ever runs `claudeterm --cloud [session id]`: the URL picks a folder and a validated id, never a command.
    func openCloud(_ url: URL) {
        guard url.host == "cloud",
              let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems else { return }
        var folder = items.first { $0.name == "folder" }?.value ?? Prefs.lastFolder
        var isDir: ObjCBool = false
        if !FileManager.default.fileExists(atPath: folder, isDirectory: &isDir) || !isDir.boolValue {
            folder = Prefs.lastFolder
        }
        var args = ["--cloud"]
        if let sid = items.first(where: { $0.name == "session" })?.value,
           sid.range(of: "^(session|cse)_[A-Za-z0-9]{8,}$", options: .regularExpression) != nil {
            args.append(sid)
        }
        open(folder: folder, args: args)
    }

    @discardableResult
    func open(folder: String, asTab: Bool = false, args: [String] = []) -> TermWindowController {
        if args.isEmpty { Prefs.lastFolder = folder }
        let c = TermWindowController(folder: folder, app: self, args: args)
        controllers.append(c)
        if asTab, let current = NSApp.keyWindow, let w = c.window {
            current.addTabbedWindow(w, ordered: .above)
            w.makeKeyAndOrderFront(nil)
        } else {
            if let key = NSApp.keyWindow, let w = c.window {
                w.setFrameTopLeftPoint(NSPoint(x: key.frame.minX + 28, y: key.frame.maxY - 28))
            }
            c.showWindow(nil)
        }
        c.window?.makeFirstResponder(c.term)
        return c
    }

    func forget(_ c: TermWindowController) {
        controllers.removeAll { $0 === c }
    }

    var current: TermWindowController? {
        controllers.first { $0.window == NSApp.keyWindow } ?? controllers.last
    }

    // MARK: actions
    @objc func newWindow(_ sender: Any?) { open(folder: current?.folder ?? Prefs.lastFolder) }
    @objc func newTab(_ sender: Any?) { open(folder: current?.folder ?? Prefs.lastFolder, asTab: true) }
    @objc func newCloudWindow(_ sender: Any?) { open(folder: current?.folder ?? Prefs.lastFolder, args: ["--cloud"]) }

    @objc func openFolder(_ sender: Any?) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.prompt = "Open in claudeterm"
        panel.directoryURL = URL(fileURLWithPath: current?.folder ?? Prefs.lastFolder)
        if panel.runModal() == .OK, let url = panel.url {
            open(folder: url.path)
        }
    }

    @objc func biggerFont(_ sender: Any?) { setFont(Prefs.fontSize + 1) }
    @objc func smallerFont(_ sender: Any?) { setFont(max(9, Prefs.fontSize - 1)) }
    @objc func resetFont(_ sender: Any?) { setFont(14) }
    func setFont(_ size: CGFloat) {
        Prefs.fontSize = size
        controllers.forEach { $0.applyFontSize() }
    }

    @objc func showAbout(_ sender: Any?) {
        NSApp.orderFrontStandardAboutPanel(options: [
            .applicationName: "claudeterm",
            .credits: NSAttributedString(string: "A cozy home for Claude Code.\nTerminal engine: SwiftTerm."),
        ])
    }

    @objc func openReadme(_ sender: Any?) {
        NSWorkspace.shared.open(URL(string: "https://github.com/PandaPawn84/claudeterm#readme")!)
    }

    // MARK: menu
    func buildMenu() {
        let main = NSMenu()

        func item(_ title: String, _ action: Selector?, _ key: String = "", _ mods: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            i.target = target
            return i
        }

        let appMenu = NSMenu()
        appMenu.addItem(item("About claudeterm", #selector(showAbout(_:)), target: self))
        appMenu.addItem(.separator())
        let services = NSMenuItem(title: "Services", action: nil, keyEquivalent: "")
        services.submenu = NSMenu()
        NSApp.servicesMenu = services.submenu
        appMenu.addItem(services)
        appMenu.addItem(.separator())
        appMenu.addItem(item("Hide claudeterm", #selector(NSApplication.hide(_:)), "h"))
        appMenu.addItem(item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]))
        appMenu.addItem(.separator())
        appMenu.addItem(item("Quit claudeterm", #selector(NSApplication.terminate(_:)), "q"))

        let fileMenu = NSMenu(title: "Shell")
        fileMenu.addItem(item("New Window", #selector(newWindow(_:)), "n", target: self))
        fileMenu.addItem(item("New Tab", #selector(newTab(_:)), "t", target: self))
        #if !STABLE
        fileMenu.addItem(item("New Cloud Session Window (Preview)", #selector(newCloudWindow(_:)), "n", [.command, .shift], target: self))
        #endif
        fileMenu.addItem(item("Open Folder…", #selector(openFolder(_:)), "o", target: self))
        fileMenu.addItem(.separator())
        fileMenu.addItem(item("Close", #selector(NSWindow.performClose(_:)), "w"))

        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(item("Copy", #selector(NSText.copy(_:)), "c"))
        editMenu.addItem(item("Paste", #selector(NSText.paste(_:)), "v"))
        editMenu.addItem(item("Select All", #selector(NSResponder.selectAll(_:)), "a"))

        let viewMenu = NSMenu(title: "View")
        viewMenu.addItem(item("Bigger", #selector(biggerFont(_:)), "+", target: self))
        viewMenu.addItem(item("Bigger", #selector(biggerFont(_:)), "=", target: self))
        viewMenu.items.last?.isHidden = true
        viewMenu.addItem(item("Smaller", #selector(smallerFont(_:)), "-", target: self))
        viewMenu.addItem(item("Actual Size", #selector(resetFont(_:)), "0", target: self))
        viewMenu.addItem(.separator())
        viewMenu.addItem(item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]))

        let windowMenu = NSMenu(title: "Window")
        windowMenu.addItem(item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"))
        windowMenu.addItem(item("Zoom", #selector(NSWindow.performZoom(_:))))
        windowMenu.addItem(.separator())
        windowMenu.addItem(item("Show Previous Tab", #selector(NSWindow.selectPreviousTab(_:)), "{", [.command, .shift]))
        windowMenu.addItem(item("Show Next Tab", #selector(NSWindow.selectNextTab(_:)), "}", [.command, .shift]))
        NSApp.windowsMenu = windowMenu

        let helpMenu = NSMenu(title: "Help")
        helpMenu.addItem(item("claudeterm Guide", #selector(openReadme(_:)), "?", target: self))

        for (title, menu) in [("claudeterm", appMenu), ("Shell", fileMenu), ("Edit", editMenu), ("View", viewMenu), ("Window", windowMenu), ("Help", helpMenu)] {
            let top = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            top.submenu = menu
            main.addItem(top)
        }
        NSApp.mainMenu = main
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
