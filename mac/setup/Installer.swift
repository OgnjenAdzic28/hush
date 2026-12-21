import Foundation

struct Installer: Sendable {
  let home: URL
  let resources: URL
  var bin: URL { home.appendingPathComponent("Library/Application Support/Hush/bin") }
  var executable: URL { bin.appendingPathComponent("hush") }
  var voiceApp: URL { home.appendingPathComponent("Applications/Hush Voice.app") }

  enum Editor: String, CaseIterable {
    case cursor = "Cursor"
    case code = "VS Code"
  }

  func editorLink(_ editor: Editor) throws -> URL {
    var config: [String: Any] = ["command": executable.path, "args": ["mcp"]]
    if editor == .code {
      config["name"] = "hush"
      config["type"] = "stdio"
    }
    let data = try JSONSerialization.data(withJSONObject: config, options: [.withoutEscapingSlashes])
    let raw = editor == .code ? String(decoding: data, as: UTF8.self) : data.base64EncodedString()
    let prefix = editor == .code ? "vscode:mcp/install?" :
      "cursor://anysphere.cursor-deeplink/mcp/install?name=hush&config="
    guard let query = raw.addingPercentEncoding(withAllowedCharacters: .alphanumerics),
          let url = URL(string: prefix + query) else { throw URLError(.badURL) }
    return url
  }

  struct Failure: LocalizedError {
    let message: String
    var errorDescription: String? { message }
  }

  func install(voice: Bool) throws {
    let archive = resources.appendingPathComponent(voice ? "hush-voice-macos.tar.gz" : "hush-macos.tar.gz")
    let task = Process()
    task.executableURL = URL(fileURLWithPath: "/bin/sh")
    task.arguments = [resources.appendingPathComponent("install.sh").path] + (voice ? ["--voice"] : [])
    // Keep the normal CLI, agent settings and shell profile independent of this app.
    task.environment = [
      "HOME": home.path, "TMPDIR": FileManager.default.temporaryDirectory.path,
      "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:" + home.path + "/.local/bin",
      "HUSH_INSTALL_ONLY": "1", "HUSH_INSTALL_DIR": bin.path,
      "HUSH_DOWNLOAD_URL": "file://" + archive.path
    ]
    let log = Pipe()
    task.standardInput = FileHandle.nullDevice
    task.standardOutput = log
    task.standardError = log
    try task.run()
    let output = log.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    guard task.terminationStatus == 0,
          FileManager.default.isExecutableFile(atPath: executable.path),
          !voice || FileManager.default.fileExists(atPath: voiceApp.path) else {
      let detail = String(decoding: output.suffix(1200), as: UTF8.self)
      throw Failure(message: detail.isEmpty ? "Setup stopped before finishing." : detail)
    }
  }
}
