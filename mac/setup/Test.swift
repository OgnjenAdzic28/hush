import Foundation

@main
struct Smoke {
  static func main() throws {
    let resources = URL(fileURLWithPath: CommandLine.arguments[1])
    let home = FileManager.default.temporaryDirectory.appendingPathComponent("Test + & Ž " + UUID().uuidString)
    let fm = FileManager.default
    try fm.createDirectory(at: home, withIntermediateDirectories: true)
    defer { try? fm.removeItem(at: home) }
    let plan = Installer(home: home, resources: resources)
    let voice = CommandLine.arguments.contains("--voice")
    try plan.install(voice: voice)
    precondition(fm.fileExists(atPath: plan.voiceApp.path) == voice)
    for name in [".zshrc", ".bash_profile", ".codex", ".agents", ".claude", ".local/bin/hush"] {
      precondition(!fm.fileExists(atPath: home.appendingPathComponent(name).path), name)
    }
    for editor in Installer.Editor.allCases {
      let url = try plan.editorLink(editor)
      let data: Data
      if editor == .cursor {
        precondition(url.scheme == "cursor" && url.host == "anysphere.cursor-deeplink" && url.path == "/mcp/install")
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)!.queryItems!
        precondition(items[0].value == "hush")
        data = Data(base64Encoded: items[1].value!)!
      } else {
        // Foundation on macOS 15 does not expose the path of an opaque URL.
        // Check the exact link handed to the application instead.
        let prefix = "vscode:mcp/install?"
        precondition(url.absoluteString.hasPrefix(prefix), url.absoluteString)
        let payload = String(url.absoluteString.dropFirst(prefix.count))
        data = Data(payload.removingPercentEncoding!.utf8)
      }
      let json = try JSONSerialization.jsonObject(with: data) as! [String: Any]
      if editor == .code {
        precondition(json["name"] as? String == "hush" && json["type"] as? String == "stdio")
      }
      precondition(json["command"] as? String == plan.executable.path)
      precondition(json["args"] as? [String] == ["mcp"])
    }
    if !voice {
      try fm.createDirectory(at: plan.voiceApp, withIntermediateDirectories: true)
      do {
        try plan.install(voice: true)
        fatalError("Unexpected replacement of an existing app")
      } catch let error as Installer.Failure {
        precondition(error.message.contains("move"))
      }
    }
    print("Private install, editor links and settings OK (Voice: \(voice))")
  }
}
