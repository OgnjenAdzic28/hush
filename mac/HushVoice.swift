import AppKit
import AVFoundation
import SwiftUI

struct Job: Decodable, Identifiable {
  let id: Int
  let goal, state, note: String
  let steps: Int
  let verified: Bool
  var active: Bool { !["stopped", "failed", "done"].contains(state) }
  var color: Color { [.blue, .purple, .teal, .indigo, .orange][(id - 1) % 5] }
}

struct Update: Decodable {
  let jobs: [Job]?
  let error, transcript, saved, partial, proposal: String?
  let ready, listening, speaking: Bool?
}

final class Channel {
  private let process = Process()
  private let input = Pipe()
  private let output = Pipe()
  private let errors = Pipe()
  private var reader: Task<Void, Never>?
  private var failures: Task<Void, Never>?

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
    reader = Task {
      do {
        for try await line in output.fileHandleForReading.bytes.lines { onLine(line) }
      } catch { onLine(error.localizedDescription) }
      await Task.detached { [process] in process.waitUntilExit() }.value
      onExit(process.terminationStatus)
    }
    failures = Task {
      do {
        for try await line in errors.fileHandleForReading.bytes.lines
        where !line.contains("[warning]") {
          onLine(line)
        }
      } catch {}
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
  @AppStorage("voiceCaptions") var captions = false {
    didSet { overlay.refresh(self) }
  }
  @Published var line = ""
  @Published var info = ""
  @Published var ready = false
  @Published var listening = false
  @Published var draft = "" {
    didSet { overlay.refresh(self) }
  }
  @Published var requireWake = true
  @Published var context = false
  @Published var conversation = false
  private let speaker = AVSpeechSynthesizer()
  @Published var busy = false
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
    case "Local reads": return "Experimental • Only exact read commands stay local."
    case "On this Mac":
      return
        "Apple Intelligence • Ask questions or propose clicks and field edits. Each change needs review."
    case "Custom":
      return "Use a trusted Hush planner executable. It receives requests and app text."
    default:
      return conversation
        ? "Desktop tasks and app outlines go to your CLI. Its usage limits apply."
        : "Your CLI handles plans and spoken answers in separate calls. Questions can share allowed app text and four prior exchanges. Plan usage applies."
    }
  }
  var active: Int { jobs.filter(\.active).count }
  func receive(_ text: String) {
    guard let event = try? JSONDecoder().decode(Update.self, from: Data(text.utf8)) else {
      info = String(text.prefix(240))
      return
    }
    if let j = event.jobs { jobs = j }
    if let path = event.saved { info = "Saved " + path }
    if let e = event.error { info = e }
    if event.ready == true {
      ready = true
      busy = false
    }
  }
  func start() {
    guard runner == nil, !allowed.isEmpty else { return }
    info = ""
    jobs = []
    busy = true
    let replies = conversation
      ? ["--conversation", Bundle.main.resourceURL!.appendingPathComponent("bin/local-reply").path]
      : []
    let readWindow = context && allowed.count == 1 && (conversation || agent != "Local reads")
    let options = allowed.flatMap { ["--allow", $0] }
      + planner + replies + (readWindow ? ["--context"] : [])
    do {
      runner = try Channel(
        "python", ["-m", "hush_voice", "--json"] + options,
        onLine: { [weak self] text in self?.receive(text) },
        onExit: { [weak self] status in
          self?.mute()
          self?.ready = false
          self?.busy = false
          self?.runner = nil
          if status != 0 && self?.info.isEmpty == true {
            self?.info = "Task runner exited. Check your setup."
          }
        })
    } catch {
      busy = false
      info = error.localizedDescription
    }
  }
  func send(_ text: String) {
    guard ready, !text.contains(where: { $0.isNewline }) else { return }
    runner?.send(text)
  }
  func mute() {
    overlay.hide()
    epoch += 1
    draft = ""
    if mic != nil { send("/withdraw") }
    mic?.cancelCapture()
    if mic != nil { info = "Microphone off" }
    mic = nil
    listening = false
    micBusy = false
  }
  func readAloud(_ text: String) {
    mute()
    speaker.stopSpeaking(at: .immediate)
    speaker.speak(AVSpeechUtterance(string: String(text.prefix(350))))
    info = "Microphone off. Press Talk to interrupt or ask another question."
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
    guard !requireWake || addressed else {
      draft = ""
      return
    }
    let command = addressed ? String(parts.dropFirst().first ?? "") : spoken
    // Replacing a partial must never insert an idle frame between words.
    draft = update.proposal == nil && update.transcript == nil ? command : ""
    if command.isEmpty { return }
    if update.proposal != nil {
      send("/preview " + command)
    } else if update.transcript != nil {
      info = spoken
      send("/spoken " + command)
    }
  }
  func talk() {
    speaker.stopSpeaking(at: .immediate)
    guard ready else { return }
    if mic != nil {
      mute()
      return
    }
    epoch += 1
    let token = epoch
    let phrase = wake.trimmingCharacters(in: .whitespaces)
    let requireWake = self.requireWake
    let early = agent == "On this Mac" && allowed.count == 1
    micBusy = true
    overlay.show(self)
    info = "Loading local speech recognition…"
    do {
      mic = try Channel(
        "python", ["-m", "hush_voice", "--json", "--listen", "--dictate", "--activity", "--model", "base.en"]
          + (early ? ["--buttons"] : []),
        onLine: { [weak self] text in
          guard let self, self.epoch == token else { return }
          guard let update = try? JSONDecoder().decode(Update.self, from: Data(text.utf8)) else {
            self.info = String(text.prefix(220))
            return
          }
          if update.listening == true {
            self.listening = true
            self.micBusy = false
            self.overlay.refresh(self)
            self.info = requireWake ? "Listening for “" + phrase + "”" : "Listening without a wake word"
          }
          if let error = update.error { self.info = error }
          self.receiveSpeech(update, requireWake: requireWake, phrase: phrase)
        },
        onExit: { [weak self] _ in
          guard let self, self.epoch == token else { return }
          self.mute()
        })
    } catch {
      micBusy = false
      overlay.hide()
      info = error.localizedDescription
    }
  }
  func stop() {
    speaker.stopSpeaking(at: .immediate)
    mute()
    busy = true
    ready = false
    runner?.close()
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

struct DeskView: View {
  @ObservedObject var desk: Desk
  @State private var confirmConnect = false
  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Hush").font(.title2.bold())
        Spacer()
        if desk.ready {
          Button(action: desk.talk) {
            Label(
              desk.listening ? "Mute" : desk.micBusy ? "Cancel" : "Talk",
              systemImage: desk.listening ? "waveform" : "mic")
          }.disabled(desk.requireWake && (desk.wake.isEmpty || desk.wake.contains(where: { $0.isWhitespace })))
        }
        Button("Quit") {
          desk.stop()
          NSApp.terminate(nil)
        }
      }
      Toggle("Show transcripts and task replies on screen", isOn: $desk.captions)
      if !desk.ready {
        Picker("Agent", selection: $desk.agent) {
          ForEach(
            ["Local reads", "On this Mac", "codex", "claude", "gemini", "Custom"], id: \.self
          ) { Text($0) }
        }
        if desk.cli {
          TextField("Model (leave blank for CLI default)", text: $desk.selectedModel)
        }
        TextField("Allowed apps, separated by commas", text: $desk.apps)
        answerSettings
        Toggle("Require a wake word", isOn: $desk.requireWake)
        if desk.requireWake {
          TextField("Wake word", text: $desk.wake)
        } else {
          Text("While Talk is on, any recognized speech can start tasks and reach your planner.")
            .font(.caption).foregroundStyle(.secondary)
        }
        if desk.agent == "Custom" {
          TextField("Absolute path to executable", text: $desk.plannerPath)
        }
        Text(desk.explanation).font(.caption).foregroundStyle(.secondary)
        HStack {
          Button("Start") { desk.start() }.disabled(
            desk.busy || desk.allowed.isEmpty
              || (desk.agent == "Custom" && !desk.plannerPath.hasPrefix("/"))
          )
          .keyboardShortcut(.defaultAction)
          if desk.cli {
            Button("Connect MCP…") { confirmConnect = true }.disabled(desk.connectBusy)
          }
        }.alert("Add Hush to " + desk.agent + "?", isPresented: $confirmConnect) {
          Button("Add server") { desk.connect() }
          Button("Cancel", role: .cancel) {}
        } message: {
          Text(
            "This adds a user-wide hush-voice-local server. It offers all Hush tools, independent of the Voice app list. Only add it to a trusted client."
          )
        }
      } else {
        TextField("Give a task or change task 2, …", text: $desk.line).textFieldStyle(
          .roundedBorder
        ).onSubmit {
          desk.send(desk.line)
          desk.line = ""
        }
        if desk.jobs.isEmpty {
          Text(example).foregroundStyle(.secondary)
        }
        ScrollView {
          LazyVStack(alignment: .leading, spacing: 10) {
            ForEach(desk.jobs.reversed()) { j in row(j) }
          }
        }.frame(maxHeight: 340)
        Divider()
        HStack {
          Text("\(desk.active) active").foregroundStyle(.secondary)
          Spacer()
          Button("Pause all") { desk.send("pause all") }
          Button("Resume all") { desk.send("resume all") }
          Button("Settings") { desk.stop() }.disabled(desk.active > 0)
        }
      }
      if !desk.draft.isEmpty {
        Text(desk.draft + "…").foregroundStyle(.secondary).lineLimit(3)
      } else if !desk.info.isEmpty {
        Text(desk.info).font(.caption).textSelection(.enabled)
      }
    }.padding(16).frame(width: 420)
  }
  @ViewBuilder private var answerSettings: some View {
    if #available(macOS 26.0, *) {
      Toggle("Answer spoken questions on this Mac", isOn: $desk.conversation)
      if desk.conversation {
        Text("Apple Intelligence uses the last four replies. Desktop tasks still go to your planner.")
          .font(.caption).foregroundStyle(.secondary)
      }
    }
    if desk.allowed.count == 1 && (desk.conversation || desk.agent != "Local reads") {
      Toggle("Include current window text with each request", isOn: $desk.context)
      if desk.context {
        Text("Voice includes this app’s text with questions and planner requests.")
          .font(.caption).foregroundStyle(.secondary)
      }
    }
  }

  private var example: String {
    let wake = desk.requireWake ? desk.wake + ", " : ""
    let prompt = (desk.conversation || desk.cli) ? "How do I ask for feedback?" : "read " + (desk.allowed.first ?? "Notes")
    return "Try “\(wake)\(prompt)”. A new request can run alongside it."
  }

  func row(_ j: Job) -> some View {
    VStack(alignment: .leading, spacing: 5) {
      HStack {
        Image(systemName: "cursorarrow").foregroundStyle(j.color)
        Text("#\(j.id) · " + j.state.capitalized).bold()
        Spacer()
        if j.state == "done" && !j.note.isEmpty {
          Button("Read aloud") { desk.readAloud(j.note) }
        }
        if j.state == "done" && j.verified && j.steps > 0 {
          Button("Save…") { desk.line = "/save \(j.id) " }
        }
        if j.active {
          if j.state == "review" {
            Button("Approve") { desk.send("approve \(j.id)") }.disabled(j.note.isEmpty)
          }
          if j.state == "paused" {
            Button("Resume") { desk.send("resume \(j.id)") }
          } else {
            Button("Pause") { desk.send("pause \(j.id)") }
          }
          Button("Edit") { desk.line = "change task \(j.id), " }
          Button("Stop") { desk.send("stop \(j.id)") }
        }
      }
      Text(j.goal).lineLimit(3)
      if !j.note.isEmpty {
        Text(j.note).font(.callout).textSelection(.enabled).fixedSize(
          horizontal: false, vertical: true)
      }
      Divider()
    }
  }
}

#if !VOICE_OVERLAY_TEST
@main struct HushVoice: App {
  @StateObject private var desk = Desk()
  var body: some Scene {
    MenuBarExtra("Hush", systemImage: desk.listening ? "waveform.circle.fill" : "waveform.circle") {
      DeskView(desk: desk)
    }.menuBarExtraStyle(.window)
  }
}
#endif
