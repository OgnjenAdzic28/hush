// Build with -DVOICE_OVERLAY_TEST and the two app sources. No mic or windows.
import AppKit
import SwiftUI

@main struct OverlayTests {
  @MainActor
  static func main() throws {
    let input = VoiceStatus.current
    let idle = VoiceStatus(phase: .listening)
    let working = VoiceStatus(phase: .working)
    let speaking = VoiceStatus(phase: .listening, speaking: true)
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
    precondition(input(false, true, [], "Hello", "", false)?.bright == true)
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
    // Prepare the real panel and route the button without ever ordering a
    // window on screen, launching an agent, or accessing the microphone.
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let desk = Desk()
    desk.listening = true
    desk.overlay.prepare(desk)
    precondition(desk.overlay.status == idle)
    desk.receive(#"{"jobs":[{"id":1,"goal":"Check","state":"working","note":"","steps":0,"verified":false}]}"#)
    precondition(desk.overlay.status == working)
    desk.receive(#"{"jobs":[{"id":1,"goal":"Check","state":"failed","note":"Connection timed out","steps":0,"verified":false}]}"#)
    precondition(desk.overlay.status?.slowConnection == true)
    var drafts = [String]()
    let observation = desk.$draft.sink { drafts.append($0) }
    for value in ["Hush open", "Hush open Notes"] {
      let data = try JSONEncoder().encode(["partial": value])
      desk.receiveSpeech(try JSONDecoder().decode(Update.self, from: data), requireWake: true, phrase: "Hush")
    }
    observation.cancel()
    precondition(drafts == ["", "open", "open Notes"])
    precondition(desk.overlay.status?.slowConnection == false)
    precondition(desk.overlay.status?.speaking == true)
    // Speech detection can lead the first draft and finish before a stale one clears.
    for active in [false, true, false] {
      let data = try JSONEncoder().encode(["speaking": active])
      desk.receiveSpeech(try JSONDecoder().decode(Update.self, from: data), requireWake: true, phrase: "Hush")
      precondition(desk.overlay.status?.speaking == active && desk.draft == "open Notes")
    }
    let button = desk.overlay.stop
    precondition(button.bounds.width >= 16 && button.bounds.height >= 16)
    precondition(button.sendAction(button.action, to: button.target))
    precondition(!desk.listening && desk.overlay.status == nil)
    precondition(desk.overlay.speechActivity == nil)
    precondition(!app.windows.contains(where: { $0.isVisible }))
    guard CommandLine.arguments.count == 2 else { return }
    let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    func render(_ name: String, _ from: VoiceStatus, _ to: VoiceStatus, _ time: TimeInterval) throws {
      let view = VoiceArtwork(from: from, to: to, elapsed: time).background(Color.white)
      let renderer = ImageRenderer(content: view.environment(\.colorScheme, name.hasPrefix("Light") ? .light : .dark))
      renderer.scale = 2
      guard let image = renderer.cgImage, image.width == 1018, image.height == 612,
            let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
      else { fatalError("Unexpected overlay frame") }
      try data.write(to: directory.appendingPathComponent(name + ".png"))
    }
    for state in [idle, working, VoiceStatus(phase: .working, slowConnection: true),
                  VoiceStatus(phase: .starting), VoiceStatus(phase: .paused),
                  VoiceStatus(phase: .review)] {
      let name = state.slowConnection ? "Slow" : state.phase.rawValue
      try render(name, state, state, 1)
    }
    let answer = VoiceStatus(phase: .listening, caption: "I only see “Ready” here.\nWhere is the blue button?")
    try render("LightReply", answer, answer, 1)
    let slow = VoiceStatus(phase: .working, slowConnection: true)
    try render("LightSlow", slow, slow, 1)
    let paused = VoiceStatus(phase: .paused)
    let weak = VoiceStatus(phase: .listening, slowConnection: true)
    let hearing = VoiceStatus(phase: .listening, speaking: true, slowConnection: true)
    for i in 0...18 {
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
    }
  }
}
