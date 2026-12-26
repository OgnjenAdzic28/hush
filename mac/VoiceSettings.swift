import AppKit
import SwiftUI

struct VoiceMenu: View {
  @ObservedObject var desk: Desk
  @Environment(\.openSettings) private var openSettings

  var body: some View {
    if desk.talking || desk.canTalk {
      Button(desk.talking ? "Stop Listening" : "Talk") { desk.talk() }
    } else {
      Button("Choose Apps to Start…", action: showSettings)
    }
    if desk.active > 0 {
      Button("Pause Tasks") { desk.send("pause all") }
      Button("Resume Tasks") { desk.send("resume all") }
      Button("Stop Tasks") { desk.send("stop all") }
    }
    if let answer = desk.lastAnswer {
      Button("Read Last Answer Aloud") { desk.readAloud(answer) }
    }
    Divider()
    Button("Settings…", action: showSettings).keyboardShortcut(",")
    Button("Quit Hush Voice") { desk.quit() }.keyboardShortcut("q")
  }

  private func showSettings() {
    // A menu bar app is not active, so its window would open behind others.
    NSApp.activate()
    openSettings()
  }
}

/// Setup only. Tasks, questions and reviews stay on the pill.
struct VoiceSettings: View {
  @ObservedObject var desk: Desk
  @State private var confirmConnect = false

  var body: some View {
    Form {
      Section("Apps") {
        TextField("Apps Hush can use", text: $desk.apps, prompt: Text("Notes, Mail"))
        Toggle("Handle routine actions automatically", isOn: $desk.automatic)
        if desk.automatic {
          note("While you speak, Hush can open apps, focus search boxes and start spreadsheet edits. To send, post or delete, name the action and item explicitly. Unclear actions wait for your click.")
        } else {
          Toggle("Make simple changes without asking", isOn: $desk.edits)
          note(desk.edits
            ? "A unique label and value can change after you finish speaking. Other changes wait for your click."
            : "Every change waits for your click.")
        }
        note("Changing apps or the agent stops the microphone and any running tasks.")
      }
      Section("Agent") {
        Picker("Agent", selection: $desk.agent) {
          ForEach(["Local reads", "On this Mac", "codex", "claude", "gemini", "Custom"], id: \.self) {
            Text($0)
          }
        }
        if desk.cli {
          TextField("Model", text: $desk.selectedModel, prompt: Text("CLI default"))
        }
        if desk.agent == "Custom" {
          TextField("Path to executable", text: $desk.plannerPath)
        }
        note(desk.explanation)
        if #available(macOS 26.0, *) {
          Toggle("Answer spoken questions on this Mac", isOn: $desk.conversation)
          if desk.conversation {
            note("Apple Intelligence uses the last four replies. Desktop tasks still go to your agent.")
          }
        }
        if desk.allowed.count == 1 && (desk.conversation || desk.agent != "Local reads") {
          Toggle("Include window text with each request", isOn: $desk.context)
        }
        if desk.cli {
          Button("Connect MCP…") { confirmConnect = true }.disabled(desk.connectBusy)
        }
        if !desk.info.isEmpty { note(desk.info) }
      }
      Section("Voice") {
        Toggle("Require a wake word", isOn: $desk.requireWake)
        if desk.requireWake {
          TextField("Wake word", text: $desk.wake)
        } else {
          note("While Hush listens, any recognized speech can start tasks and reach your agent.")
        }
        Toggle("Show replies under the pill", isOn: $desk.captions)
        note("Questions, problems and reviews always show. Your speech stays off screen.")
      }
    }
    .onChange(of: desk.options) { desk.applySettings() }
    .formStyle(.grouped).frame(width: 460).fixedSize(horizontal: false, vertical: true)
    .alert("Add Hush to " + desk.agent + "?", isPresented: $confirmConnect) {
      Button("Add server") { desk.connect() }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text(
        "This adds a user-wide hush-voice-local server. It offers all Hush tools, independent of the Voice app list. Only add it to a trusted client."
      )
    }
  }

  private func note(_ text: String) -> some View {
    Text(text).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
  }
}
