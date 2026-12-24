import AppKit

// Use Launch Services so this app predates the first Hush process.
if CommandLine.arguments.count == 2 {
    let config = NSWorkspace.OpenConfiguration()
    config.activates = false
    config.addsToRecentItems = false
    config.createsNewApplicationInstance = true
    let url = URL(fileURLWithPath: CommandLine.arguments[1])
    NSWorkspace.shared.openApplication(at: url, configuration: config) { app, error in
        exit(app != nil && error == nil ? 0 : 1)
    }
    dispatchMain()
}

final class Details: NSButton {
    let extra = NSTextField(labelWithString: "Additional information")
    var requests = 0
    override func accessibilityPerformShowAlternateUI() -> Bool {
        requests += 1
        extra.isHidden = false
        return true
    }
    override func accessibilityPerformShowDefaultUI() -> Bool {
        extra.isHidden = true
        return true
    }
    override func isAccessibilityAlternateUIVisible() -> Bool { !extra.isHidden }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let root = Bundle.main.bundleURL.deletingLastPathComponent()
let window = NSWindow(contentRect: NSRect(x: 142, y: 150, width: 488, height: 310),
                      styleMask: [.titled, .closable], backing: .buffered, defer: false)
window.title = Bundle.main.bundleURL.lastPathComponent
window.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopWindow)) - 1)
window.hasShadow = false
let details = Details(frame: NSRect(x: 30, y: 20, width: 210, height: 80))
details.title = "Details"
details.extra.frame = NSRect(x: 30, y: 160, width: 240, height: 30)
details.extra.isHidden = true
window.contentView!.addSubview(details)
window.contentView!.addSubview(details.extra)
window.acceptsMouseMovedEvents = true
var disturbed = false
NSEvent.addLocalMonitorForEvents(matching: [.mouseMoved, .leftMouseDown, .rightMouseDown, .otherMouseDown]) {
    if $0.window == window { disturbed = true }
    return $0
}
window.orderBack(nil)
var last = ""
Timer.scheduledTimer(withTimeInterval: 0.015, repeats: true) { _ in
    if FileManager.default.fileExists(atPath: root.appendingPathComponent("stop").path) { app.terminate(nil) }
    disturbed = disturbed || app.isActive || window.isKeyWindow
    let state = "\(getpid()) \(details.requests) \(!details.extra.isHidden) \(disturbed)"
    if last != state {
        try! state.write(to: root.appendingPathComponent("state"), atomically: true, encoding: .utf8)
        last = state
    }
}
Timer.scheduledTimer(withTimeInterval: 55, repeats: false) { _ in app.terminate(nil) }
app.run()
