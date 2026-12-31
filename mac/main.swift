// Whiteboard.app: runs wifi.py while it is open, and opens the board in your browser.
import AppKit

final class App: NSObject, NSApplicationDelegate {
    let server = Process(), keepAlive = Pipe(), output = Pipe()
    let title = NSTextField(labelWithString: "Starting…"), note = NSTextField(wrappingLabelWithString: "")
    let button = NSButton(title: "Open whiteboard", target: nil, action: nil)
    var window: NSWindow!, url: URL?, quitting = false, awake: NSObjectProtocol?

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenu(); buildWindow()
        // Downloads carry their own copy of the server; a build made without one uses the Mac's Python.
        let packed = Bundle.main.resourceURL!.appendingPathComponent("server/whiteboard-server")
        if FileManager.default.isExecutableFile(atPath: packed.path) {
            server.executableURL = packed; server.arguments = ["--app"]
        } else {
            let paths = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/Library/Frameworks/Python.framework/Versions/Current/bin/python3", "/usr/bin/python3"]
            guard let python = paths.first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else { return fail("Python 3 is missing. Install it from python.org, then open Whiteboard again.") }
            server.executableURL = URL(fileURLWithPath: python); server.arguments = ["-B", Bundle.main.path(forResource: "wifi", ofType: "py")!, "--app"]
        }
        server.standardInput = keepAlive; server.standardOutput = output; server.standardError = output
        var text = ""
        output.fileHandleForReading.readabilityHandler = { h in
            let d = h.availableData; if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async {
                guard self.url == nil else { return }
                text += String(decoding: d, as: UTF8.self)
                if let line = text.split(separator: "\n").first(where: { $0.hasPrefix("READY ") }), text.hasSuffix("\n") { self.ready(URL(string: String(line.dropFirst(6)))) }
            }
        }
        server.terminationHandler = { p in DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
            if self.quitting { return }
            if self.url != nil && p.terminationStatus == 0 { NSApp.terminate(nil); return } // another copy is already running it
            let last = text.split(separator: "\n").last.map(String.init) ?? ""
            self.fail(last.isEmpty ? "It stopped unexpectedly. Quit and open Whiteboard again." : last)
        } }
        do { try server.run() } catch { fail(error.localizedDescription) }
        awake = ProcessInfo.processInfo.beginActivity(options: [.idleSystemSleepDisabled, .userInitiated], reason: "Whiteboard is linked to your phone")
    }
    func ready(_ u: URL?) {
        url = u; title.stringValue = "Whiteboard is running"
        note.stringValue = "To draw from your phone, click Phone at the top of the whiteboard and scan the code. Keep this app open while you draw."
        button.isEnabled = true; open()
    }
    func fail(_ why: String) { url = nil; title.stringValue = "Whiteboard could not start"; note.stringValue = why; button.isEnabled = false; window.makeKeyAndOrderFront(nil) }
    @objc func open() { if let u = url { NSWorkspace.shared.open(u) } }

    func buildWindow() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 400, height: 190), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Whiteboard"; window.isReleasedWhenClosed = false; window.center()
        title.font = .systemFont(ofSize: 20, weight: .semibold); note.textColor = .secondaryLabelColor; note.stringValue = " "
        button.target = self; button.action = #selector(open); button.keyEquivalent = "\r"; button.isEnabled = false
        let quit = NSButton(title: "Quit", target: NSApp, action: #selector(NSApplication.terminate(_:)))
        let row = NSStackView(views: [button, quit]), all = NSStackView(views: [title, note, row])
        all.orientation = .vertical; all.alignment = .leading; all.spacing = 14; all.edgeInsets = NSEdgeInsets(top: 22, left: 24, bottom: 22, right: 24)
        note.preferredMaxLayoutWidth = 352; window.contentView = all; window.makeKeyAndOrderFront(nil)
    }
    func buildMenu() {
        let bar = NSMenu(), item = NSMenuItem(), menu = NSMenu()
        let o = menu.addItem(withTitle: "Open whiteboard", action: #selector(open), keyEquivalent: "o"); o.target = self
        menu.addItem(.separator()); menu.addItem(withTitle: "Quit Whiteboard", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.submenu = menu; bar.addItem(item); NSApp.mainMenu = bar
    }
    // Clicking the Dock icon brings the board back.
    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows v: Bool) -> Bool { window.makeKeyAndOrderFront(nil); open(); return false }
    func applicationWillTerminate(_ n: Notification) { quitting = true; if server.isRunning { server.terminate() } }
}
let app = NSApplication.shared, delegate = App()
app.delegate = delegate; app.setActivationPolicy(.regular); app.run()
