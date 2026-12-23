// A disposable foreground app for scripts/live live_spaces.
import AppKit

let root = URL(fileURLWithPath: CommandLine.arguments[1])
let target = Int(CommandLine.arguments[2])!
let app = NSApplication.shared

func file(_ name: String) -> URL { root.appendingPathComponent(name) }

func onScreen() -> Bool {
    let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
    guard let windows = list as? [[String: Any]] else { return true }
    return windows.contains {
        $0[kCGWindowOwnerPID as String] as? Int == target &&
            $0[kCGWindowLayer as String] as? Int == 0
    }
}

final class Harness: NSObject, NSWindowDelegate {
    let cover = NSWindow(
        contentRect: NSRect(x: 200, y: 180, width: 480, height: 300),
        styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
    var ending = false
    var entered = false

    func start() {
        guard onScreen() else { app.terminate(nil); return }
        cover.title = "Hush disposable Space check"
        cover.collectionBehavior = [.fullScreenPrimary]
        cover.delegate = self
        cover.makeKeyAndOrderFront(nil)
        app.activate()
        cover.toggleFullScreen(nil)
        Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [self] _ in
            if ending { return }
            if FileManager.default.fileExists(atPath: file("stop").path) || getppid() == 1 {
                finish()
            } else if entered && (onScreen() || !cover.isOnActiveSpace || !app.isActive) {
                FileManager.default.createFile(atPath: file("changed").path, contents: nil)
            }
        }
        Timer.scheduledTimer(withTimeInterval: 45, repeats: false) { [self] _ in finish() }
    }

    func finish() {
        if ending { return }
        ending = true
        if cover.styleMask.contains(.fullScreen) { cover.toggleFullScreen(nil) }
        else { app.terminate(nil) }
    }

    func windowDidExitFullScreen(_ note: Notification) {
        FileManager.default.createFile(atPath: file("returned").path, contents: nil)
        app.terminate(nil)
    }

    func windowDidEnterFullScreen(_ note: Notification) {
        if !onScreen() && cover.isOnActiveSpace && app.isActive {
            entered = true
            FileManager.default.createFile(atPath: file("full").path, contents: nil)
        }
    }
}

app.setActivationPolicy(.regular)
let harness = Harness()
DispatchQueue.main.async { harness.start() }
app.run()
