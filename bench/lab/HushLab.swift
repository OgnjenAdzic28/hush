// The Hush Bench lab: an AppKit app built to be measured. Every scenario
// logs, as one JSON object per line, the moment the app really finished
// reacting, on CLOCK_UPTIME_RAW in milliseconds: the clock Rust's Instant
// reads on macOS. The bench compares that with when Hush answered.
//
// It opens behind everything without activating, and logs activation, the
// clipboard changing and the front app becoming the lab, so the bench can
// count every way it could have disturbed the user.
//
// Build: swiftc -O HushLab.swift -o HushLab
// Run:   HushLab LOG_PATH

import AppKit

let logPath = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "/tmp/hush-lab.log"
FileManager.default.createFile(atPath: logPath, contents: nil)
let logHandle = FileHandle(forWritingAtPath: logPath)!

func uptime() -> Double { Double(clock_gettime_nsec_np(CLOCK_UPTIME_RAW)) / 1e6 }

func log(_ event: String, _ fields: [String: Any] = [:]) {
  var line = fields
  line["e"] = event
  line["t"] = uptime()
  guard let data = try? JSONSerialization.data(withJSONObject: line, options: [.sortedKeys]) else { return }
  logHandle.write(data)
  logHandle.write("\n".data(using: .utf8)!)
}

/// Takes keys and logs each with when it arrived, for timeline jitter.
final class Pad: NSView {
  override var acceptsFirstResponder: Bool { true }
  override func keyDown(with e: NSEvent) { log("key", ["k": e.charactersIgnoringModifiers ?? ""]) }
  override func mouseDown(with e: NSEvent) { window?.makeFirstResponder(self); log("pad click") }
  override func draw(_ r: NSRect) { NSColor.systemIndigo.setFill(); bounds.fill() }
  override func accessibilityRole() -> NSAccessibility.Role? { .group }
  override func accessibilityLabel() -> String? { "Pad" }
  override func isAccessibilityElement() -> Bool { true }
}

final class Lab: NSObject, NSApplicationDelegate, NSTextFieldDelegate, NSTableViewDataSource, NSTableViewDelegate {
  var window: NSWindow!
  var big: NSWindow!
  let status = NSTextField(labelWithString: "Status idle")
  let input = NSTextField(frame: NSRect(x: 20, y: 470, width: 520, height: 24))
  var rows: [String] = (1...60).map { "Row \($0)" }
  let table = NSTableView()
  var runs = 0
  var clipboard = NSPasteboard.general.changeCount

  func applicationDidFinishLaunching(_ n: Notification) {
    let menu = NSMenu(); let appItem = NSMenuItem(); menu.addItem(appItem)
    let appMenu = NSMenu(); appMenu.addItem(withTitle: "Quit", action: #selector(NSApp.terminate), keyEquivalent: "q"); appItem.submenu = appMenu
    NSApp.mainMenu = menu

    window = NSWindow(contentRect: NSRect(x: 160, y: 120, width: 900, height: 640), styleMask: [.titled, .closable], backing: .buffered, defer: false)
    window.title = "Hush Lab"
    let v = window.contentView!

    // Settle: each button sets the status after a known delay. "Two phase"
    // shows a working state at once and the result later; "Burst" changes
    // the status ten times, 30 ms apart, before the result.
    let delays: [(String, Int)] = [("Load 0", 0), ("Load 40", 40), ("Load 250", 250), ("Load 900", 900)]
    for (i, (title, _)) in delays.enumerated() {
      let b = NSButton(title: title, target: self, action: #selector(load(_:))); b.frame = NSRect(x: 20 + i * 110, y: 590, width: 100, height: 30); b.tag = i; v.addSubview(b)
    }
    let two = NSButton(title: "Two phase", target: self, action: #selector(twoPhase)); two.frame = NSRect(x: 460, y: 590, width: 100, height: 30); v.addSubview(two)
    let burst = NSButton(title: "Burst", target: self, action: #selector(burstPressed)); burst.frame = NSRect(x: 570, y: 590, width: 100, height: 30); v.addSubview(burst)
    status.frame = NSRect(x: 20, y: 550, width: 600, height: 24); v.addSubview(status)

    // Typing: every change of the field is logged with its whole value.
    input.placeholderString = "Input"; input.delegate = self; v.addSubview(input)
    let clear = NSButton(title: "Clear input", target: self, action: #selector(clearInput)); clear.frame = NSRect(x: 560, y: 467, width: 120, height: 30); v.addSubview(clear)

    // Refs: a list that reorders, grows at the top and renames a row.
    let scroll = NSScrollView(frame: NSRect(x: 20, y: 150, width: 300, height: 300))
    let column = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("name")); column.title = "Name"; column.width = 260
    table.addTableColumn(column); table.dataSource = self; table.delegate = self; table.headerView = nil
    scroll.documentView = table; scroll.hasVerticalScroller = true; v.addSubview(scroll)
    for (i, (title, action)) in [("Reorder", #selector(reorder)), ("Insert top", #selector(insertTop)), ("Rename row", #selector(rename)), ("Reset rows", #selector(resetRows))].enumerated() {
      let b = NSButton(title: title, target: self, action: action); b.frame = NSRect(x: 340, y: 410 - i * 40, width: 120, height: 30); v.addSubview(b)
    }

    let pad = Pad(frame: NSRect(x: 500, y: 150, width: 380, height: 260)); v.addSubview(pad)

    // Size: a second window of 600 buttons, each its own element (labels
    // side by side would merge into one outline line).
    big = NSWindow(contentRect: NSRect(x: 220, y: 100, width: 1200, height: 800), styleMask: [.titled], backing: .buffered, defer: false)
    big.title = "Lab Big"
    let grid = big.contentView!
    for i in 0..<600 {
      let b = NSButton(title: "Cell \(i)", target: nil, action: nil)
      b.frame = NSRect(x: 10 + (i % 20) * 59, y: 760 - (i / 20) * 25, width: 58, height: 24)
      b.font = .systemFont(ofSize: 9)
      grid.addSubview(b)
    }

    window.orderBack(nil)
    big.orderBack(nil)
    // The disturbance watch: the clipboard, and the lab becoming the front
    // app, sampled every 10 ms.
    Timer.scheduledTimer(withTimeInterval: 0.01, repeats: true) { _ in
      let count = NSPasteboard.general.changeCount
      if count != self.clipboard { self.clipboard = count; log("CLIPBOARD") }
      if NSWorkspace.shared.frontmostApplication?.processIdentifier == getpid() { log("FRONT") }
    }
    log("ready")
  }

  func finish(_ id: String) {
    runs += 1
    status.stringValue = "Status \(id) done \(runs)"
    log("done", ["id": id, "run": runs])
  }

  @objc func load(_ sender: NSButton) {
    let delays = [0, 40, 250, 900]
    let id = sender.title
    log("pressed", ["id": id])
    let ms = delays[sender.tag]
    if ms == 0 { finish(id); return }
    DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(ms)) { self.finish(id) }
  }

  @objc func twoPhase() {
    log("pressed", ["id": "Two phase"])
    status.stringValue = "Status working"
    DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(600)) { self.finish("Two phase") }
  }

  @objc func burstPressed() {
    log("pressed", ["id": "Burst"])
    for i in 1...10 {
      DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(30 * i)) { self.status.stringValue = "Status burst \(i)" }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(330)) { self.finish("Burst") }
  }

  @objc func clearInput() { input.stringValue = ""; log("value", ["v": ""]) }
  func controlTextDidChange(_ n: Notification) { log("value", ["v": input.stringValue]) }

  func numberOfRows(in tableView: NSTableView) -> Int { rows.count }
  func tableView(_ tableView: NSTableView, viewFor column: NSTableColumn?, row: Int) -> NSView? {
    let cell = NSTextField(labelWithString: rows[row]); return cell
  }
  // Reverses the first 12 rows, which stay on screen, so every one of
  // them is seen before and after.
  @objc func reorder() { rows.replaceSubrange(0..<12, with: rows[0..<12].reversed()); table.reloadData(); log("rows", ["how": "reorder"]) }
  @objc func insertTop() { rows.insert("Row new \(rows.count + 1)", at: 0); table.reloadData(); log("rows", ["how": "insert"]) }
  @objc func rename() { if let i = rows.firstIndex(of: "Row 7") { rows[i] = "Row seven" }; table.reloadData(); log("rows", ["how": "rename"]) }
  @objc func resetRows() { rows = (1...60).map { "Row \($0)" }; table.reloadData(); log("rows", ["how": "reset"]) }

  func applicationDidBecomeActive(_ n: Notification) {
    let front = NSWorkspace.shared.frontmostApplication?.processIdentifier == getpid()
    log(front ? "ACTIVATED" : "synthetic active")
  }
  // A lane tool such as Doorman hides apps an agent launches; the lab shows
  // itself again without activating, as the fixture does.
  func applicationDidHide(_ n: Notification) { log("hidden"); NSApp.unhideWithoutActivation() }
}

let app = NSApplication.shared
let lab = Lab(); app.delegate = lab
app.run()
