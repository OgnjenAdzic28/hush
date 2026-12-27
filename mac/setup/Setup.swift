import AppKit
import SwiftUI

@main
struct SetupApp: App {
  var body: some Scene {
    Window("Hush Setup", id: "setup") {
      Setup(installer: Installer(home: FileManager.default.homeDirectoryForCurrentUser,
                                 resources: Bundle.main.resourceURL!))
    }.windowResizability(.contentSize)
  }
}

struct Setup: View {
  let installer: Installer
  @State private var voice = false
  @State private var installing = false
  @State private var installed = false
  @State private var failure: String?
  @Environment(\.openURL) private var openURL

  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      Label(installed ? "Connect your apps" : "Set up Hush",
            systemImage: installed ? "checkmark.circle.fill" : "cursorarrow.rays")
        .font(.largeTitle.bold())
      if installed {
        connections
      } else {
        Text("Install the MCP server for your account. Your Terminal settings and existing agent connections stay as they are.")
        GroupBox {
          VStack(alignment: .leading, spacing: 8) {
            Toggle("Include Hush Voice", isOn: $voice).font(.headline)
            Text("Adds a menu bar app to ~/Applications. Downloads Python, its dependencies and an English speech model. Your Mac transcribes speech locally.")
              .foregroundStyle(.secondary)
          }.padding(8)
        }.disabled(installing)
        Text(installer.executable.path).font(.caption.monospaced()).textSelection(.enabled)
        HStack {
          if installing {
            ProgressView().controlSize(.small)
            Text(voice ? "Preparing Voice and its model…" : "Installing the server…")
          }
          Spacer()
          Button("Install", action: install).keyboardShortcut(.defaultAction).disabled(installing)
        }
      }
      if let failure {
        ScrollView {
          Text(failure).foregroundStyle(.red).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
        }.frame(maxHeight: 100)
      }
    }
    .fixedSize(horizontal: false, vertical: true).frame(width: 480, alignment: .leading)
    .padding(30)
  }

  @ViewBuilder private var connections: some View {
    Text("Choose an editor and review the server it asks to add. For Claude Desktop, open the downloaded extension and confirm installation.")
    HStack {
      ForEach(Installer.Editor.allCases, id: \.self) { editor in
        Button(editor.rawValue) {
          do {
            let url = try installer.editorLink(editor)
            openURL(url) { accepted in
              failure = accepted ? nil : "Couldn’t open \(editor.rawValue). Check that it’s installed."
            }
          } catch { failure = error.localizedDescription }
        }
      }
      Link("Claude Desktop ↗", destination: URL(string: "https://github.com/OgnjenAdzic28/hush/releases/download/v0.7.0/hush-macos.mcpb")!)
    }
    Divider()
    Text("Grant access to the app that runs Hush").font(.headline)
    Text("Enable Accessibility for clicks and typing. Allow Screen Recording for screenshots. Reopen that app if macOS asks.")
    HStack {
      Link("Accessibility", destination: URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
      Link("Screen Recording", destination: URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture")!)
    }
    if voice {
      Text("Open Hush Voice and press Talk when you’re ready to allow microphone access.")
      Button("Show Hush Voice in Finder") {
        NSWorkspace.shared.activateFileViewerSelecting([installer.voiceApp])
      }
    }
  }

  private func install() {
    installing = true
    failure = nil
    let plan = installer
    let includeVoice = voice
    Task {
      defer { installing = false }
      do {
        try await Task.detached { try plan.install(voice: includeVoice) }.value
        installed = true
      } catch { failure = error.localizedDescription }
    }
  }
}
