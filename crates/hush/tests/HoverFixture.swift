import AppKit

@MainActor
final class Pad: NSView {
    var moves = 0
    override func mouseMoved(with event: NSEvent) { moves += 1 }
}

@MainActor
final class HoverWindow: NSWindow {
    let pad = Pad(frame: NSRect(x: 20, y: 10, width: 200, height: 80))
    var seen = 0
    var presses = 0
    override func sendEvent(_ event: NSEvent) {
        if event.type == .leftMouseDown { presses += 1 }
        if event.type == .mouseMoved,
           event.cgEvent?.getIntegerValueField(.eventSourceUserData) == 0x4855_5348 {
            seen += 1
            let delivered = HushHover.deliver(event, to: pad)
            let state = "\(seen) \(pad.moves) \(presses) \(isKeyWindow) \(NSApp.isActive)"
            try! state.write(to: stateFile, atomically: true, encoding: .utf8)
            if delivered { return }
        }
        super.sendEvent(event)
    }
}

let root = Bundle.main.bundleURL.deletingLastPathComponent()
let stateFile = root.appendingPathComponent("state")
@main
enum Main {
    @MainActor static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        let win = HoverWindow(contentRect: NSRect(x: 110, y: 110, width: 380, height: 220),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        win.title = "Hush hover test"
        win.hasShadow = false
        win.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopWindow)) - 1)
        win.contentView!.addSubview(win.pad)
        win.pad.addTrackingArea(NSTrackingArea(rect: win.pad.bounds, options: [
            .activeAlways, .mouseMoved, .mouseEnteredAndExited, .inVisibleRect
        ], owner: win.pad, userInfo: nil))
        win.acceptsMouseMovedEvents = true
        win.orderBack(nil)
        Timer.scheduledTimer(withTimeInterval: 60, repeats: false) { _ in NSApp.terminate(nil) }
        // The Rust guard removes this directory on success and on failure.
        Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { _ in
            if !FileManager.default.fileExists(atPath: root.path) { NSApp.terminate(nil) }
        }
        // Launch can change activation and key status before the first turn of the run loop.
        DispatchQueue.main.async {
            try! String(getpid()).write(to: root.appendingPathComponent("pid"), atomically: true, encoding: .utf8)
            let state = app.isActive || win.isKeyWindow ? "active at startup" : "ready"
            try! state.write(to: stateFile, atomically: true, encoding: .utf8)
        }
        app.run()
    }
}
