import AppKit

let root = Bundle.main.bundleURL.deletingLastPathComponent()
func file(_ name: String) -> URL { root.appendingPathComponent(name) }
let app = NSApplication.shared
app.setActivationPolicy(.regular)
final class Pad: NSView {
  var moves = 0, drags = 0, clicks = 0
  override func mouseMoved(with event: NSEvent) { moves += 1 }
  override func mouseDown(with event: NSEvent) { clicks += 1 }
  override func mouseDragged(with event: NSEvent) { drags += 1 }
  override func draw(_ rect: NSRect) {
    NSColor.blue.setFill()
    bounds.fill()
  }
}

final class Harness: NSObject, NSApplicationDelegate {
  let win = NSWindow(
    contentRect: NSRect(x: 120, y: 150, width: 420, height: 290), styleMask: [.titled, .closable],
    backing: .buffered, defer: false)
  let pad = Pad(frame: NSRect(x: 15, y: 10, width: 280, height: 60))
  let field = NSTextField(frame: NSRect(x: 15, y: 180, width: 350, height: 26))
  let box = NSButton(checkboxWithTitle: "Agree", target: nil, action: nil)
  let slide = NSSlider(value: 0, minValue: 0, maxValue: 100, target: nil, action: nil)
  let label = NSTextField(labelWithString: "Count 0")
  let focusTrial = FileManager.default.fileExists(atPath: file("focus-trial").path)
  var previous: NSRunningApplication?
  var expires: TimeInterval = 0
  let switchTest = FileManager.default.fileExists(atPath: file("switch-test").path)
  var activations = 0, handoffs = 0, wrong = 0
  var sibling: NSWindow?
  @objc func wrongDocument() { wrong += 1 }
  func applicationDidBecomeActive(_ notification: Notification) { activations += 1 }
  var delivered = 0
  var count = 0, marks = 0, focus = 0, moves = 0, clips = 0, switches = 0, samples = 0
  var prev = NSWorkspace.shared.frontmostApplication?.processIdentifier
  var mouse = CGEvent(source: nil)?.location
  var cb = NSPasteboard.general.changeCount
  var last = [String: Int]()
  @objc func increment() {
    count += 1
    if switchTest && NSWorkspace.shared.frontmostApplication?.processIdentifier == getpid() {
      label.stringValue = "Switch away"
      _ = previous?.activate(options: [.activateIgnoringOtherApps])
      return
    }
    label.stringValue = "Count \(count)"
  }
  var opened = 0, saved = 0
  var events: [Double] = []
  func event() {
    events.append(Date().timeIntervalSince1970)
    try? JSONSerialization.data(withJSONObject: events).write(to: file("events.json"), options: .atomic)
  }
  @objc func choose() {
    event()
    let panel = NSOpenPanel()
    panel.directoryURL = root
    panel.level = win.level
    panel.beginSheetModal(for: win) { [self] response in
      event()
      if response == .OK, panel.urls.count == 1,
        panel.url?.resolvingSymlinksInPath() == file("Folder/Input file.txt").resolvingSymlinksInPath() {
        opened += 1
      }
    }
  }
  @objc func export() {
    event()
    let panel = NSSavePanel()
    panel.directoryURL = root
    panel.level = win.level
    panel.beginSheetModal(for: win) { [self] response in
      event()
      if response == .OK,
        let dest = panel.url, dest.lastPathComponent == "Export file.txt",
        dest.deletingLastPathComponent().resolvingSymlinksInPath().path == root.resolvingSymlinksInPath().path,
        FileManager.default.createFile(atPath: dest.path, contents: Data("export".utf8)) {
        saved += 1
      }
    }
  }
  @objc func mark() { marks += 1 }
  func applicationDidFinishLaunching(_ notification: Notification) {
    let menu = NSMenu()
    let ai = NSMenuItem()
    menu.addItem(ai)
    ai.submenu = NSMenu()
    let item = NSMenuItem()
    menu.addItem(item)
    let sub = NSMenu(title: "Test")
    item.submenu = sub
    sub.addItem(withTitle: "Mark", action: #selector(mark), keyEquivalent: "").target = self
    if focusTrial {
      sub.addItem(withTitle: "Shortcut", action: #selector(mark), keyEquivalent: "9").target = self
    }
    NSApp.mainMenu = menu
    win.title = root.lastPathComponent.hasPrefix("BenchA") ? "First target" : "Second target"
    win.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopWindow)) - 1)
    win.hasShadow = false
    win.collectionBehavior = [.ignoresCycle, .stationary]
    let button = NSButton(title: "Increment", target: self, action: #selector(increment))
    button.frame = NSRect(x: 15, y: 225, width: 135, height: 30)
    label.frame = NSRect(x: 165, y: 230, width: 145, height: 20)
    field.placeholderString = "Name"
    box.frame = NSRect(x: 15, y: 135, width: 140, height: 26)
    slide.frame = NSRect(x: 15, y: 85, width: 260, height: 28)
    slide.setAccessibilityLabel("Amount")
    for view in [button, label, field, box, slide] as [NSView] { win.contentView!.addSubview(view) }
    if FileManager.default.fileExists(atPath: file("Input file.txt").path) {
      let second = NSWindow(contentRect: win.frame, styleMask: [.titled], backing: .buffered, defer: false)
      second.level = win.level
      second.title = "Other document"
      second.hasShadow = false
      let decoy = NSButton(title: "Attach", target: self, action: #selector(wrongDocument))
      decoy.frame = NSRect(x: 20, y: 20, width: 120, height: 30)
      second.contentView!.addSubview(decoy)
      second.orderBack(nil)
      sibling = second
      let chooseButton = NSButton(title: "Attach", target: self, action: #selector(choose))
      chooseButton.frame = NSRect(x: 170, y: 135, width: 100, height: 28)
      let exportButton = NSButton(title: "Export", target: self, action: #selector(export))
      exportButton.frame = NSRect(x: 280, y: 135, width: 100, height: 28)
      win.contentView!.addSubview(chooseButton)
      win.contentView!.addSubview(exportButton)
    }
    win.contentView!.addSubview(pad)
    pad.addTrackingArea(
      NSTrackingArea(
        rect: pad.bounds, options: [.activeAlways, .mouseMoved, .mouseEnteredAndExited, .inVisibleRect], owner: pad,
        userInfo: nil))
    NSEvent.addLocalMonitorForEvents(matching: .mouseMoved) { [self] e in
      if e.window == win && pad.frame.contains(e.locationInWindow)
        && abs(e.locationInWindow.x - 120) < 1 { delivered += 1 }
      return e
    }
    win.acceptsMouseMovedEvents = true
    win.orderBack(nil)
    Timer.scheduledTimer(withTimeInterval: 0.01, repeats: true) { [self] _ in sample() }
    Timer.scheduledTimer(withTimeInterval: 150, repeats: false) { _ in NSApp.terminate(nil) }
  }
  func sample() {
    if FileManager.default.fileExists(atPath: file("stop").path) {
      NSApp.terminate(nil)
      return
    }
    let front = NSWorkspace.shared.frontmostApplication?.processIdentifier
    if switchTest && FileManager.default.fileExists(atPath: file("restore").path) {
      try? FileManager.default.removeItem(at: file("restore"))
      NSApp.unhideWithoutActivation()
      sibling?.orderBack(nil)
      win.orderBack(nil)
      try? Data().write(to: file("ready"))
    }
    if switchTest && FileManager.default.fileExists(atPath: file("begin-switch").path) {
      try? FileManager.default.removeItem(at: file("begin-switch"))
      if let original = NSWorkspace.shared.frontmostApplication, original.processIdentifier != getpid() {
        previous = original
        expires = ProcessInfo.processInfo.systemUptime + 3
        _ = NSRunningApplication.current.activate(options: [.activateIgnoringOtherApps])
      }
    }
    if switchTest && front == getpid() && expires > 0 && ProcessInfo.processInfo.systemUptime > expires {
      expires = 0
      _ = previous?.activate(options: [.activateIgnoringOtherApps])
    }
    if switchTest && label.stringValue == "Switch away" && front != nil && front != getpid() {
      expires = 0
      handoffs += 1
      label.stringValue = "Background"
    }
    if prev != front {
      switches += 1
      prev = front
    }
    if front == getpid() { focus += 1 }
    let p = CGEvent(source: nil)?.location
    if p != mouse {
      moves += 1
      mouse = p
    }
    let c = NSPasteboard.general.changeCount
    if cb != c {
      clips += 1
      cb = c
    }
    samples += 1
    let value = field.stringValue
    let code: Int = value.hasPrefix("bench-") ? (Int(value.dropFirst(6)) ?? -1) : -1
    let state: [String: Int] = [
      "hover": pad.moves, "received": delivered, "drag": pad.drags, "click": pad.clicks, "count": count, "mark": marks,
      "agree": box.state == .on ? 1 : 0, "amount": slide.integerValue,
      "wrong": wrong, "handoffs": handoffs, "name": code, "opened": opened, "saved": saved,
      "front": focus, "switch": switches, "pointer": moves, "clipboard": clips,
      "pid": Int(getpid()), "active": Int(front ?? 0), "activations": activations,
    ]
    if last != state || samples % 10 == 0 {
      var out = state
      out["samples"] = samples
      try? JSONSerialization.data(withJSONObject: out).write(
        to: file("state.json"), options: .atomic)
      last = state
    }
    if focusTrial && FileManager.default.fileExists(atPath: file("activate").path) {
      try? FileManager.default.removeItem(at: file("activate"))
      NSRunningApplication.current.activate(options: [.activateIgnoringOtherApps])
    }
    if focus > 0 && !focusTrial && !switchTest { NSApp.terminate(nil) }
  }
}
let harness = Harness()
app.delegate = harness
app.run()
