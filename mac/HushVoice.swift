import AppKit
import AVFoundation
import SwiftUI

struct Job: Decodable, Identifiable {
  let id: Int
  let goal, state, note: String
  let steps: Int
  let verified: Bool
  var app, window: String?
  var active: Bool { !["stopped", "failed", "done"].contains(state) }
  var working: Bool { ["queued", "working", "stopping"].contains(state) }
  /// Hush needs an answer. A task the user paused has no note.
  var asking: Bool { state == "paused" && !note.isEmpty }
}

struct Update: Decodable {
  let jobs: [Job]?
  let error, transcript, partial, proposal: String?
  let ready, listening, speaking: Bool?
}

final class Channel {
  private let process = Process()
  private let input = Pipe()
  private let output = Pipe()
  private let errors = Pipe()

  @MainActor
  init(
    _ command: String, _ args: [String], onLine: @escaping @MainActor (String) -> Void,
    onExit: @escaping @MainActor (Int32) -> Void
  ) throws {
    let root = Bundle.main.resourceURL!
    let path = try String(contentsOf: root.appendingPathComponent("path"), encoding: .utf8)
    let target =
      command == "python"
      ? try String(contentsOf: root.appendingPathComponent("python"), encoding: .utf8) : command
    process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
    process.arguments = [target] + args
    process.currentDirectoryURL = root
    process.standardInput = input
    process.standardOutput = output
    process.standardError = errors
    let env = ProcessInfo.processInfo.environment
    var vars = env
    vars["PATH"] =
      root.path + "/bin:"
      + path
    vars["PYTHONNOUSERSITE"] = "1"
    vars["PYTHONDONTWRITEBYTECODE"] = "1"
    vars.removeValue(forKey: "PYTHONPATH")
    process.environment = vars
    try process.run()
    Self.read(errors) { line in if !line.contains("[warning]") { onLine(line) } }
    Self.read(output, onLine) { [process] in
      // The pipe closed, so the exit follows without a wait worth noticing.
      process.waitUntilExit()
      onExit(process.terminationStatus)
    }
  }

  // FileHandle.bytes serializes reads across every pipe in the app, so one
  // silent stderr would hold back all output until its process exits.
  static func read(
    _ pipe: Pipe, _ onLine: @escaping @MainActor (String) -> Void,
    onEnd: @escaping @MainActor () -> Void = {}
  ) {
    var pending = Data()
    pipe.fileHandleForReading.readabilityHandler = { file in
      let data = file.availableData
      pending.append(data)
      var lines = pending.split(separator: 10, omittingEmptySubsequences: false)
      pending = data.isEmpty ? Data() : Data(lines.removeLast())
      let text = lines.filter { !$0.isEmpty }.map { String(decoding: $0, as: UTF8.self) }
      if data.isEmpty { file.readabilityHandler = nil }
      DispatchQueue.main.async {
        MainActor.assumeIsolated {
          text.forEach(onLine)
          if data.isEmpty { onEnd() }
        }
      }
    }
  }

  func send(_ text: String) {
    if process.isRunning {
      try? input.fileHandleForWriting.write(contentsOf: Data((text + "\n").utf8))
    }
  }
  // The dictation helper cannot read EOF during model loading.
  func cancelCapture() {
    if process.isRunning { process.terminate() }
    close()
  }
  func close() { try? input.fileHandleForWriting.close() }
}

@MainActor
final class Desk: ObservableObject {
  let overlay = VoiceOverlay()
  @Published var jobs: [Job] = [] {
    didSet { overlay.updateJobs(self, previous: oldValue) }
  }
  @AppStorage("voiceCaptions") var captions = true {
    didSet { overlay.refresh(self) }
  }
  @AppStorage("automaticActions") var automatic = true
  /// Off until the user turns it on. An update must not start changing things unasked.
  @AppStorage("directEdits") var edits = false
  @Published var info = ""
  @Published var ready = false
  @Published var listening = false
  @Published var draft = "" {
    didSet { overlay.refresh(self) }
  }
  /// The finished words, shown until their result replaces them.
  @Published private(set) var heard = ""
  @Published var requireWake = true
  @Published var context = false
  @Published var conversation = false
  private let speaker = AVSpeechSynthesizer()
  @Published var micBusy = false
  @Published var connectBusy = false
  @AppStorage("apps") var apps = ""
  @AppStorage("agent") var agent = "Local reads"
  @AppStorage("codexModel") var codexModel = ""
  @AppStorage("claudeModel") var claudeModel = ""
  @AppStorage("geminiModel") var geminiModel = ""
  var selectedModel: String {
    get {
      switch agent {
      case "codex": return codexModel
      case "claude": return claudeModel
      default: return geminiModel
      }
    }
    set {
      switch agent {
      case "codex": codexModel = newValue
      case "claude": claudeModel = newValue
      default: geminiModel = newValue
      }
    }
  }
  @AppStorage("plannerPath") var plannerPath = ""
  @AppStorage("wake") var wake = "Hush"
  private var runner: Channel?
  private var mic: Channel?
  private var connection: Channel?
  private var epoch = 0
  private var running: [String] = []
  private var talkWhenReady = false
  private var restarting = false
  private var prepared = false
  private var problem = ""
  /// "Hush" on its own keeps listening for the request after a pause.
  private var attentiveUntil = Date.distantPast
  var allowed: [String] {
    apps.components(separatedBy: ",").map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
      .filter { !$0.isEmpty }
  }
  var cli: Bool { ["codex", "claude", "gemini"].contains(agent) }
  var planner: [String] {
    switch agent {
    case "Local reads": return ["--instant"]
    case "On this Mac":
      return [
        "--buttons", "--planner", Bundle.main.resourceURL!.appendingPathComponent("bin/local-planner").path,
      ]
    case "Custom": return ["--planner", plannerPath]
    default:
      let model = selectedModel.trimmingCharacters(in: .whitespacesAndNewlines)
      return ["--agent", agent] + (model.isEmpty ? [] : ["--agent-model", model])
    }
  }
  var explanation: String {
    switch agent {
    case "Local reads":
      return (automatic || edits ? "Reads and simple changes stay" : "Reads stay")
        + " on this Mac. Choose an agent to ask questions or do more."
    case "On this Mac":
      return "Apple Intelligence • Ask questions or propose clicks and field edits. "
        + (automatic ? "Unclear changes need review." : "Each proposed step needs review.")
    case "Custom":
      return "Use a trusted Hush planner executable. It receives requests and app text."
    default:
      return conversation
        ? "Desktop tasks and app outlines go to your CLI. Its usage limits apply."
        : "Your CLI handles plans and spoken answers in separate calls. Questions can share allowed app text and four prior exchanges. Plan usage applies."
    }
  }
  var active: Int { jobs.filter(\.active).count }
  var lastAnswer: String? { jobs.last { $0.state == "done" && !$0.note.isEmpty }?.note }
  var talking: Bool { listening || micBusy }
  var canTalk: Bool {
    !allowed.isEmpty && (agent != "Custom" || plannerPath.hasPrefix("/"))
      && (!requireWake || !wake.isEmpty && !wake.contains(where: \.isWhitespace))
  }
  init() {
    Self.keepCaptionChoice(.standard)
    // Existing installations keep their previous review policy.
    let saved = UserDefaults.standard
    if saved.object(forKey: "automaticActions") == nil {
      saved.set((saved.string(forKey: "apps") ?? "").isEmpty, forKey: "automaticActions")
    }
  }

  /// Captions used to be off unless turned on. Keep that for a Mac that is already set up.
  static func keepCaptionChoice(_ saved: UserDefaults) {
    guard saved.object(forKey: "voiceCaptions") == nil else { return }
    saved.set((saved.string(forKey: "apps") ?? "").isEmpty, forKey: "voiceCaptions")
  }

  /// What the runner may do. It keeps these until it exits.
  var options: [String] {
    let replies = conversation
      ? ["--conversation", Bundle.main.resourceURL!.appendingPathComponent("bin/local-reply").path]
      : []
    let readWindow = context && allowed.count == 1 && (conversation || agent != "Local reads")
    return allowed.flatMap { ["--allow", $0] }
      + planner + replies + (readWindow ? ["--context"] : []) + (edits ? ["--edits"] : [])
      + (automatic ? ["--automatic"] : [])
  }
  func receive(_ text: String) {
    guard let event = try? JSONDecoder().decode(Update.self, from: Data(text.utf8)) else {
      problem = String(text.prefix(240))
      return
    }
    if let j = event.jobs { jobs = j }
    if let e = event.error { overlay.notify(self, e) }
    if event.ready == true && !restarting {
      ready = true
      if talkWhenReady {
        talkWhenReady = false
        listen()
      }
    }
  }
  private func start() {
    jobs = []
    problem = ""
    running = options
    do {
      runner = try Channel(
        "python", ["-m", "hush_voice", "--json"] + running,
        onLine: { [weak self] text in self?.receive(text) },
        onExit: { [weak self] status in self?.runnerExited(status) })
    } catch {
      mute()
      overlay.notify(self, error.localizedDescription)
    }
  }
  private func runnerExited(_ status: Int32) {
    runner = nil
    ready = false
    if restarting {
      restarting = false
      if talkWhenReady { start() }
      return
    }
    mute()
    if status != 0 { overlay.notify(self, problem.isEmpty ? "Hush Voice stopped. Try Talk again." : problem) }
  }
  func send(_ text: String) {
    guard ready, !text.contains(where: { $0.isNewline }) else { return }
    runner?.send(text)
  }
  func approve(_ id: Int) { send("approve \(id)") }
  func skip(_ id: Int) { send("stop \(id)") }
  func mute() {
    epoch += 1
    talkWhenReady = false
    if mic != nil { send("/withdraw") }
    mic?.cancelCapture()
    mic = nil
    listening = false
    micBusy = false
    prepared = false
    attentiveUntil = .distantPast
    heard = ""
    draft = ""
    // Unfinished tasks and a pending review keep the pill until they end.
    if jobs.contains(where: { $0.working || $0.state == "review" }) {
      overlay.refresh(self)
    } else {
      overlay.hide()
    }
  }
  /// The pill's button: microphone first, then the tasks still running.
  func stopFromPill() {
    if talking { mute() } else if active > 0 { send("stop all") } else { overlay.hide() }
  }
  func readAloud(_ text: String) {
    mute()
    speaker.stopSpeaking(at: .immediate)
    speaker.speak(AVSpeechUtterance(string: String(text.prefix(350))))
  }
  func receiveSpeech(_ update: Update, requireWake: Bool, phrase: String) {
    if let speaking = update.speaking {
      overlay.speechActivity = speaking
      overlay.refresh(self)
      return
    }
    if update.proposal == "" {
      send("/withdraw")
      return
    }
    guard let spoken = update.transcript ?? update.partial ?? update.proposal else { return }
    let parts = spoken.split(separator: " ", maxSplits: 1)
    let addressed = parts.first.map {
      String($0).trimmingCharacters(in: .punctuationCharacters).lowercased() == phrase.lowercased()
    } ?? false
    if spoken.isEmpty {
      // The turn ended. Keep its words up while the final transcript arrives.
      if !draft.isEmpty {
        heard = draft
        overlay.keepHeard(self)
      }
      draft = ""
      return
    }
    guard !requireWake || addressed || Date() < attentiveUntil else {
      if automatic { send("/withdraw") }
      draft = ""
      return
    }
    let command = addressed ? String(parts.dropFirst().first ?? "") : spoken
    if update.transcript != nil {
      attentiveUntil = command.isEmpty ? Date().addingTimeInterval(8) : .distantPast
      heard = command
      overlay.keepHeard(self)
      prepared = false
    } else if !prepared {
      // Safe reads only, so the work can start as soon as the request is complete.
      prepared = true
      send("/prepare")
    }
    // Replacing a partial must never insert an idle frame between words.
    draft = update.proposal == nil && update.transcript == nil ? command : ""
    if command.isEmpty {
      if automatic { send("/withdraw") }
      return
    }
    if update.proposal != nil {
      send("/preview " + command)
    } else if update.transcript != nil {
      send("/spoken " + command)
    } else if automatic {
      send("/partial " + command)
    }
  }
  func talk() {
    speaker.stopSpeaking(at: .immediate)
    guard !talking else {
      mute()
      return
    }
    guard canTalk else { return }
    applySettings()
    micBusy = true
    overlay.show(self)
    if ready {
      listen()
      return
    }
    talkWhenReady = true
    if runner == nil { start() }
  }
  /// End the microphone and tasks that still have the old settings, such as an
  /// app that was just removed. The next Talk starts with the new ones.
  func applySettings() {
    guard let runner, !restarting, running != options else { return }
    restarting = true
    ready = false
    mute()
    runner.close()
  }
  private func listen() {
    epoch += 1
    let token = epoch
    let phrase = wake.trimmingCharacters(in: .whitespaces)
    let requireWake = self.requireWake
    let early = !automatic && agent == "On this Mac" && allowed.count == 1
    problem = ""
    do {
      mic = try Channel(
        "python", ["-m", "hush_voice", "--json", "--listen", "--dictate", "--activity", "--model", "base.en"]
          + (early ? ["--buttons"] : []),
        onLine: { [weak self] text in
          guard let self, self.epoch == token else { return }
          guard let update = try? JSONDecoder().decode(Update.self, from: Data(text.utf8)) else {
            self.problem = String(text.prefix(220))
            return
          }
          if update.listening == true {
            self.listening = true
            self.micBusy = false
            self.overlay.refresh(self)
          }
          if let error = update.error {
            self.send("/withdraw")
            self.overlay.notify(self, error)
          }
          self.receiveSpeech(update, requireWake: requireWake, phrase: phrase)
        },
        onExit: { [weak self] _ in
          guard let self, self.epoch == token else { return }
          let reason = self.problem
          self.mute()
          self.overlay.notify(self, reason.isEmpty ? "The microphone stopped. Try Talk again." : reason)
        })
    } catch {
      mute()
      overlay.notify(self, error.localizedDescription)
    }
  }
  func quit() {
    speaker.stopSpeaking(at: .immediate)
    mute()
    runner?.close()
    NSApp.terminate(nil)
  }
  func connect() {
    guard !connectBusy, cli else { return }
    let bin = Bundle.main.resourceURL!.appendingPathComponent("bin/hush").path
    let args =
      ["mcp", "add"] + (agent == "codex" ? [] : ["--scope", "user"]) + ["hush-voice-local"]
      + (agent == "gemini" ? [] : ["--"]) + [bin, "mcp"]
    connectBusy = true
    do {
      connection = try Channel(
        agent, args, onLine: { [weak self] text in self?.info = String(text.prefix(180)) },
        onExit: { [weak self] rc in
          self?.connectBusy = false
          if rc == 0 { self?.info = "Connected. Start a new agent session." }
        })
      connection?.close()
    } catch {
      connectBusy = false
      info = error.localizedDescription
    }
  }
}

#if !VOICE_OVERLAY_TEST
/// No window opens during use. The pill shows the work, and Settings opens only from the menu.
@main struct HushVoice: App {
  @StateObject private var desk = Desk()
  var body: some Scene {
    MenuBarExtra("Hush Voice", systemImage: desk.listening ? "waveform.circle.fill" : "waveform.circle") {
      VoiceMenu(desk: desk)
    }
    Settings { VoiceSettings(desk: desk) }
  }
}
#endif
