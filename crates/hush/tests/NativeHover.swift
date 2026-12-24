import AppKit

let root = Bundle.main.bundleURL.deletingLastPathComponent()
let app = NSApplication.shared
app.setActivationPolicy(.regular)

if FileManager.default.fileExists(atPath: root.appendingPathComponent("windowless").path) {
    Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { _ in
        if FileManager.default.fileExists(atPath: root.appendingPathComponent("stop").path) {
            app.terminate(nil)
        }
    }
    Timer.scheduledTimer(withTimeInterval: 55, repeats: false) { _ in app.terminate(nil) }
    try! "\(getpid())".write(to: root.appendingPathComponent("state"), atomically: true, encoding: .utf8)
    app.run()
    exit(0)
}

final class Pad: NSView {
    var hits: [Int] = []
    override func mouseMoved(with event: NSEvent) {
        hits.append(Int(event.locationInWindow.x))
    }
}

let pad = Pad(frame: NSRect(x: 25, y: 15, width: 255, height: 80))
let win = NSWindow(contentRect: NSRect(x: 142, y: 150, width: 488, height: 310),
                   styleMask: [.titled, .closable], backing: .buffered, defer: false)
win.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopWindow)) - 1)
win.title = Bundle.main.bundleURL.lastPathComponent
win.hasShadow = false
win.contentView!.addSubview(pad)
pad.addTrackingArea(NSTrackingArea(rect: pad.bounds, options: [
    .mouseEnteredAndExited, .mouseMoved, .activeAlways, .inVisibleRect
], owner: pad, userInfo: nil))
win.acceptsMouseMovedEvents = true
var seen = 0
var disturbed = false
NSEvent.addLocalMonitorForEvents(matching: [.mouseMoved, .leftMouseDown, .rightMouseDown, .otherMouseDown]) { event in
    if event.window == win {
        if event.type == .mouseMoved { seen += 1 } else { disturbed = true }
    }
    return event
}
if FileManager.default.fileExists(atPath: root.appendingPathComponent("slow-order").path) {
    // Simulate building a view hierarchy after NSWindow creation. A 350 ms
    // delay here caused both inside moves to miss on the 0.9.1 release.
    Thread.sleep(forTimeInterval: 0.35)
}
win.orderBack(nil)
var last = ""
Timer.scheduledTimer(withTimeInterval: 0.015, repeats: true) { _ in
    if FileManager.default.fileExists(atPath: root.appendingPathComponent("stop").path) { app.terminate(nil) }
    disturbed = disturbed || app.isActive || win.isKeyWindow
    let state = "\(getpid()) \(seen) \(disturbed) \(pad.hits)"
    if last != state {
        try! state.write(to: root.appendingPathComponent("state"), atomically: true, encoding: .utf8)
        last = state
    }
}
Timer.scheduledTimer(withTimeInterval: 55, repeats: false) { _ in app.terminate(nil) }
app.run()
