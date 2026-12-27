// Build with -DVOICE_OVERLAY_TEST and the Voice app sources. No mic or windows.
import AppKit
import SwiftUI

@main struct OverlayTests {
  @MainActor
  static func main() throws {
    let trigger = WakePhrase("Hush Voice")
    precondition(trigger.valid && !WakePhrase("  ").valid && !WakePhrase("...").valid)
    precondition(trigger.command("Hush") == nil)
    precondition(trigger.command("Hush, set the margin to 30") == nil)
    precondition(trigger.command("Hush voices, set the margin to 30") == nil)
    precondition(trigger.command("Ask Hush Voice to set the margin to 30") == nil)
    precondition(trigger.command("HUSH. Voice!") == "")
    precondition(trigger.command("Hush   Voice, Set Title to A  B") == "Set Title to A  B")
    precondition(WakePhrase("Hush").command("Hush, read this") == "read this")
    let input = VoiceStatus.current
    let idle = VoiceStatus(phase: .listening)
    let working = VoiceStatus(phase: .working)
    let speaking = VoiceStatus(phase: .listening, speaking: true)
    interruptedTransitions()
    var spin = VoiceSpin()
    spin.update(idle, at: 0)
    precondition(spin.sample(at: 2).angle - spin.sample(at: 1).angle == 15)
    spin.update(speaking, at: 2)
    for i in 1...100 {
      let t = 2 + Double(i) / 100
      let frame = spin.sample(at: t)
      let velocity = (spin.sample(at: t + 0.0001).angle - spin.sample(at: t - 0.0001).angle) / 0.0002
      precondition(abs(frame.speed - velocity) < 0.001)
    }
    precondition(abs(spin.sample(at: 4).angle - spin.sample(at: 3).angle - 90) < 0.001)
    spin.update(idle, at: 4)
    let interrupted = spin.sample(at: 4.2)
    spin.update(speaking, at: 4.2)
    precondition(spin.sample(at: 4.2) == interrupted)
    spin.update(working, at: 5)
    precondition(spin.sample(at: 6).speed == 15)
    spin.update(VoiceStatus(phase: .paused), at: 6)
    precondition(!spin.moving && spin.sample(at: 6).angle == spin.sample(at: 8).angle)
    precondition(input(false, false, [], "", "", false) == nil)
    precondition(input(true, false, [], "", "", false)?.phase == .starting)
    precondition(input(false, true, [], "", "", false) == idle)
    precondition(input(false, true, [], "Hello", "", false) == speaking)
    func job(_ state: String) -> Job {
      Job(id: 1, goal: "Check", state: state, note: "", steps: 0, verified: false)
    }
    for state in ["stopped", "done", "failed"] {
      precondition(input(false, true, [job(state)], "", "", false) == idle)
    }
    for state in ["working", "queued", "stopping"] {
      precondition(input(false, true, [job("paused"), job(state)], "", "", false) == working)
    }
    precondition(input(false, true, [job("paused")], "", "", false)?.phase == .paused)
    precondition(input(false, true, [job("working"), job("review")], "", "", false)?.phase == .review)
    // An unanswered question gives way to the next request, even once that ends.
    func asking(_ id: Int) -> Job {
      Job(id: id, goal: "Check", state: "paused", note: "Which month?", steps: 0, verified: false)
    }
    precondition(input(false, true, [asking(1)], "", "", false)?.phase == .question)
    precondition(input(false, true, [asking(0), job("done")], "", "", false) == idle)
    // With the mic off, only unfinished work and results keep the pill.
    precondition(input(false, false, [job("paused")], "", "", false) == nil)
    precondition(input(false, false, [job("working")], "", "", false)?.phase == .working)
    precondition(input(false, false, [job("done")], "", "14 seats", false)?.phase == .off)
    try readsWhileAnotherPipeIsSilent()
    // Prepare the real panel and route the button without ever ordering a
    // window on screen, launching an agent, or accessing the microphone.
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    try savedChoices()
    let desk = Desk()
    desk.listening = true
    desk.overlay.prepare(desk)
    precondition(desk.overlay.status == idle)
    let target = desk.overlay.stop.window!.frame
    precondition(target.size == VoiceArtwork.stopFrame.size)
    desk.receive(#"{"jobs":[{"id":1,"goal":"Check","state":"working","note":"","steps":0,"verified":false}]}"#)
    precondition(desk.overlay.status == working && desk.overlay.stop.window?.frame == target)
    desk.receive(#"{"jobs":[{"id":1,"goal":"Check","state":"failed","note":"Connection timed out","steps":0,"verified":false}]}"#)
    precondition(desk.overlay.status?.slowConnection == true)
    desk.receive(#"{"jobs":[{"id":2,"goal":"Check","state":"review","note":"Save?","steps":0,"verified":false}]}"#)
    precondition(desk.overlay.reviewing?.id == 2 && desk.overlay.status?.slowConnection == false)
    desk.receive(#"{"jobs":[]}"#)
    precondition(desk.overlay.reviewing == nil && desk.overlay.status?.slowConnection == true)
    // A partial match must never open the eight-second follow-up window.
    for (kind, value) in [("transcript", "Hush."), ("partial", "Open Notes")] {
      let data = try JSONEncoder().encode([kind: value])
      desk.receiveSpeech(try JSONDecoder().decode(Update.self, from: data), requireWake: true, phrase: trigger)
      precondition(desk.draft.isEmpty)
    }
    var drafts = [String]()
    let observation = desk.$draft.sink { drafts.append($0) }
    for value in ["Hush open", "Hush open Notes"] {
      let data = try JSONEncoder().encode(["partial": value])
      desk.receiveSpeech(try JSONDecoder().decode(Update.self, from: data), requireWake: true, phrase: WakePhrase("Hush"))
    }
    observation.cancel()
    precondition(drafts == ["", "open", "open Notes"])
    precondition(desk.overlay.status?.slowConnection == false)
    precondition(desk.overlay.status?.speaking == true)
    // Speech detection can lead the first draft and finish before a stale one clears.
    for active in [false, true, false] {
      let data = try JSONEncoder().encode(["speaking": active])
      desk.receiveSpeech(try JSONDecoder().decode(Update.self, from: data), requireWake: true, phrase: WakePhrase("Hush"))
      precondition(desk.overlay.status?.speaking == active && desk.draft == "open Notes")
    }
    try conversation(desk)
    let button = desk.overlay.stop
    precondition(button.bounds.width >= 16 && button.bounds.height >= 16)
    precondition(button.sendAction(button.action, to: button.target))
    precondition(!desk.listening && desk.overlay.status == nil)
    precondition(desk.overlay.speechActivity == nil)
    precondition(!app.windows.contains(where: { $0.isVisible }))
    guard CommandLine.arguments.count == 2 else { return }
    let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    func render(_ name: String, _ from: VoiceStatus, _ to: VoiceStatus, _ time: TimeInterval) throws {
      let paper = Color(red: 0.96, green: 0.95, blue: 0.93)
      let initial = VoiceSequence(from, at: -1)
      let view = VoiceArtwork(sequence: VoiceSequence(to, after: initial, at: 0), now: time)
        .background(name.hasPrefix("Light") ? paper : Color(white: 0.14))
      let renderer = ImageRenderer(content: view.environment(\.colorScheme, name.hasPrefix("Light") ? .light : .dark))
      renderer.scale = 2
      guard let image = renderer.cgImage, image.width == 1018, image.height == 880,
            let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
      else { fatalError("Unexpected overlay frame") }
      try data.write(to: directory.appendingPathComponent(name + ".png"))
    }
    for state in [idle, working, VoiceStatus(phase: .working, slowConnection: true),
                  VoiceStatus(phase: .starting), VoiceStatus(phase: .paused),
                  VoiceStatus(phase: .review), VoiceStatus(phase: .question), VoiceStatus(phase: .off)] {
      let name = state.slowConnection ? "Slow" : state.phase.rawValue
      try render(name, state, state, 1)
      try render("Light" + name, state, state, 1)
    }
    let answer = VoiceStatus(phase: .listening, caption: "I only see “Ready” here.\nWhere is the blue button?")
    try render("Speaking", speaking, speaking, 1)
    try render("LightSpeaking", speaking, speaking, 1)
    try render("LightReply", answer, answer, 1)
    let done = VoiceStatus(phase: .listening, caption: "Capacity is now 30.\nSeats left: 14\nRoom is now Studio B.")
    try render("Done", done, done, 1)
    try render("Reply", idle, done, 0.15)
    for (name, note) in [("Review", "Replace “Studio A” with “Studio B” in the text?"),
                         ("ReviewLong", "Set “Notes” to “" + String(repeating: "Bring a sketch. ", count: 32) + "”?")] {
      let proposal = Job(id: 1, goal: "", state: "review", note: note, steps: 0, verified: false, app: "TextEdit", window: "Notice")
      let card = ReviewCard(job: proposal, waiting: name == "Review" ? 0 : 1) { _ in }
      for (suffix, progress) in [("", 1.0), ("Entering", 0.45), ("Leaving", 0.25)] {
        let renderer = ImageRenderer(content: card.modifier(VoiceReveal(progress: progress)))
        renderer.scale = 2
        try NSBitmapImageRep(cgImage: renderer.cgImage!).representation(using: .png, properties: [:])!
          .write(to: directory.appendingPathComponent("Card" + name + suffix + ".png"))
      }
    }
    let slow = VoiceStatus(phase: .working, slowConnection: true)
    let paused = VoiceStatus(phase: .paused)
    let weak = VoiceStatus(phase: .listening, slowConnection: true)
    let hearing = VoiceStatus(phase: .listening, speaking: true, slowConnection: true)
    for i in 0...23 {
      let t = Double(i) / 60
      try render("hear-\(i)", hearing, weak, t)
      try render("think-\(i)", weak, slow, t)
      try render("rest-\(i)", slow, weak, t)
      try render("start-\(i)", idle, working, t)
      try render("pause-\(i)", working, paused, t)
      try render("resume-\(i)", paused, working, t)
      try render("slow-\(i)", working, slow, t)
      try render("end-\(i)", working, idle, t)
      try render("LightReply-\(i)", idle, answer, t)
      try render("Update-\(i)", answer, done, t)
      try render("Dismiss-\(i)", done, idle, t)
    }
  }

  // A short syllable can begin and end while the result is still arriving.
  static func interruptedTransitions() {
    let working = VoiceSequence(VoiceStatus(phase: .working), at: 0)
    var status = VoiceStatus(phase: .listening, caption: "Done")
    let result = VoiceSequence(status, after: working, at: 1)
    status.speaking = true
    let talking = VoiceSequence(status, after: result, at: 1.04)
    status.speaking = false
    let quiet = VoiceSequence(status, after: talking, at: 1.11)
    let peak = talking.speech.value(at: 1.11)
    precondition(peak > 0 && peak < 1 && quiet.speech.value(at: 1.11) == peak)
    precondition(quiet.speech.value(at: 1.4) == 0)
    precondition(quiet.phase.from == .working && quiet.phase.start == result.phase.start)
    precondition(quiet.activity.start == result.activity.start)
    precondition(quiet.caption.start == result.caption.start && quiet.caption.to == "Done")
    status.slowConnection = true
    let slow = VoiceSequence(status, after: quiet, at: 2)
    status.slowConnection = false
    let restored = VoiceSequence(status, after: slow, at: 2.08)
    precondition(restored.warning.value(at: 2.08) == slow.warning.value(at: 2.08))
    precondition(restored.warning.value(at: 2.4) == 0)

    let review = VoiceSequence(VoiceStatus(phase: .review, showsReview: true), after: slow, at: 3)
    precondition(review.caption.from.isEmpty && review.warning.value(at: 3) == 0)
    // The job stays in review while speech moves the card aside.
    status = VoiceStatus(phase: .review, speaking: true, caption: "Try again", slowConnection: true)
    let returned = VoiceSequence(status, after: review, at: 4)
    precondition(returned.caption.progress(at: 4.1, duration: VoiceReveal.entry) == 0)
    precondition(returned.warning.value(at: 4.1) == 0)
    let resumed = VoiceSequence(status, after: returned, at: 4.11)
    precondition(resumed.detailsStart == returned.detailsStart)
    precondition(resumed.caption.progress(at: 4.5, duration: VoiceReveal.entry) == 1)
    precondition(resumed.warning.value(at: 4.5) == 1)
  }

  /// An update keeps captions as they were and never turns on changes without review.
  @MainActor
  static func savedChoices() throws {
    let name = "hush-voice-check-\(ProcessInfo.processInfo.processIdentifier)"
    let saved = UserDefaults(suiteName: name)!
    defer { saved.removePersistentDomain(forName: name) }
    for (apps, choice, expected) in [(nil, nil, true), ("Notes", nil, false),
                                     ("Notes", true, true), (nil, false, false)] as [(String?, Bool?, Bool)] {
      saved.set(apps, forKey: "apps")
      saved.set(choice, forKey: "voiceCaptions")
      Desk.keepCaptionChoice(saved)
      precondition(saved.bool(forKey: "voiceCaptions") == expected)
    }
    let mine = UserDefaults.standard
    for key in ["directEdits", "apps"] { mine.removeObject(forKey: key) }
    defer { for key in ["directEdits", "apps", "voiceCaptions"] { mine.removeObject(forKey: key) } }
    let desk = Desk()
    desk.apps = "Notes, Mail"
    precondition(!desk.edits && !desk.options.contains("--edits"))
    desk.edits = true
    precondition(desk.options.contains("--edits") && desk.options.contains("Mail"))
    desk.apps = "Notes"
    desk.edits = false
    precondition(!desk.options.contains("--edits") && !desk.options.contains("Mail"))
  }

  /// The runner's "ready" must arrive while its stderr stays open and empty.
  @MainActor
  static func readsWhileAnotherPipeIsSilent() throws {
    let silent = [Pipe(), Pipe()], output = Pipe()
    var lines = [String](), ended = false
    for pipe in silent { Channel.read(pipe) { _ in } }
    Channel.read(output, { lines.append($0) }) { ended = true }
    let write = output.fileHandleForWriting
    try write.write(contentsOf: Data("ready\nsplit li".utf8))
    let deadline = Date().addingTimeInterval(3)
    while lines.isEmpty && Date() < deadline { RunLoop.main.run(until: Date().addingTimeInterval(0.01)) }
    precondition(lines == ["ready"] && !ended)
    try write.write(contentsOf: Data("ne\nlast".utf8))
    try write.close()
    while !ended && Date() < deadline { RunLoop.main.run(until: Date().addingTimeInterval(0.01)) }
    precondition(lines == ["ready", "split line", "last"])
  }

  /// The pill never echoes partial or final speech.
  @MainActor
  static func conversation(_ desk: Desk) throws {
    func hear(_ kind: String, _ text: String) throws {
      let data = try JSONEncoder().encode([kind: text])
      desk.receiveSpeech(try JSONDecoder().decode(Update.self, from: data), requireWake: true, phrase: WakePhrase("Hush"))
    }
    func jobs(_ rows: String...) { desk.receive("{\"jobs\":[" + rows.joined(separator: ",") + "]}") }
    func row(_ id: Int, _ state: String, _ note: String = "") -> String {
      "{\"id\":\(id),\"goal\":\"Go\",\"state\":\"\(state)\",\"note\":\"\(note)\",\"steps\":0,\"verified\":false,\"app\":\"TextEdit\"}"
    }
    let captions = desk.captions
    desk.captions = true
    defer { desk.captions = captions }
    var status: VoiceStatus? { desk.overlay.status }
    try hear("partial", "Hush, set the capacity")
    precondition(status?.caption == "")
    try hear("partial", "")
    precondition(status?.caption == "")
    try hear("transcript", "Hush. Set the capacity to 30.")
    jobs(row(1, "working"), row(2, "working"))
    precondition(status?.caption == "" && status?.phase == .working)
    jobs(row(1, "done", "Capacity is now 30."), row(2, "working"))
    jobs(row(1, "done", "Capacity is now 30."), row(2, "done", "Room is now Studio B."))
    precondition(status?.caption == "Capacity is now 30.\nRoom is now Studio B.")
    precondition(desk.lastAnswer == "Room is now Studio B.")
    jobs(row(3, "paused", "Which room?"))
    try hear("partial", "Hush, the")
    precondition(status?.caption == "")
    try hear("partial", "Something unrelated")
    precondition(status?.caption == "Which room?" && status?.phase == .question)
    // A review shows with captions off, and moves aside while the user speaks.
    desk.captions = false
    jobs(row(4, "review", "Click Send?"), row(5, "review", "Click Save?"))
    precondition(desk.overlay.reviewing?.id == 4 && status?.phase == .review && status?.caption == "")
    try hear("partial", "Hush, wait")
    precondition(desk.overlay.reviewing == nil && status?.caption == "")
    precondition(status?.phase == .review && status?.showsReview == false)
    try hear("partial", "")
    precondition(desk.overlay.reviewing?.id == 4 && status?.showsReview == true)
    jobs(row(4, "stopped"), row(5, "stopped"))
    precondition(desk.overlay.reviewing == nil && status?.phase == .listening)
    desk.receive(#"{"error":"Which task?"}"#)
    precondition(status?.caption == "Which task?")
    // Failures and questions show with captions and the microphone off. Results do not.
    try hear("partial", "Hush, go")
    try hear("partial", "")
    jobs(row(6, "working"), row(7, "working"))
    desk.listening = false
    desk.overlay.refresh(desk)
    precondition(status?.phase == .working && status?.caption == "")
    jobs(row(6, "done", "Saved."), row(7, "failed", "Notes is busy."), row(8, "working"))
    precondition(status?.caption == "Notes is busy.")
    jobs(row(8, "paused", "Which note?"))
    precondition(status?.caption == "Notes is busy.\nWhich note?" && status?.phase == .off)
    desk.listening = true
    // The wake word can come before a pause.
    try hear("partial", "How many seats?")
    precondition(desk.draft.isEmpty)
    try hear("transcript", "Hush.")
    try hear("partial", "How many seats?")
    precondition(desk.draft == "How many seats?" && status?.caption == "")
    try hear("transcript", "How many seats?")
    precondition(status?.caption != "How many seats?")
  }
}
