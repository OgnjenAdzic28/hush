import AppKit
import SwiftUI

struct VoiceStatus: Equatable {
  enum Phase: String {
    case starting = "Starting"
    case listening = "Listening"
    case working = "Working"
    case review = "Review"
    case paused = "Paused"

    var width: CGFloat {
      switch self {
      case .listening: return 89
      case .working: return 84
      case .starting: return 83
      case .review, .paused: return 78
      }
    }
  }

  let phase: Phase
  var speaking = false
  var caption = ""
  var slowConnection = false

  static func current(loading: Bool, listening: Bool, jobs: [Job], draft: String,
                      caption: String, slowConnection: Bool) -> Self? {
    if loading { return Self(phase: .starting) }
    guard listening else { return nil }
    let active = jobs.filter(\.active)
    let phase: Phase
    if active.contains(where: { $0.state == "review" }) {
      phase = .review
    } else if active.contains(where: { $0.state != "paused" }) {
      phase = .working
    } else {
      phase = active.isEmpty ? .listening : .paused
    }
    return Self(phase: phase, speaking: !draft.isEmpty, caption: caption,
                slowConnection: slowConnection)
  }

  var bright: Bool { speaking || phase == .working }
}

// Coordinates in the mark are at 2x. Keep the pointer steady as the glass moves.
private struct Petals: Shape {
  func path(in rect: CGRect) -> Path {
    var p = Path()
    p.move(to: CGPoint(x: 21, y: 23))
    for (x, y, a, b, c, d): (CGFloat, CGFloat, CGFloat, CGFloat, CGFloat, CGFloat) in [
      (67, 10, 24, 1, 51, -8),
      (102, 41, 87, 2, 108, 21),
      (91, 87, 119, 54, 113, 81),
      (45, 101, 85, 110, 61, 116),
      (10, 69, 24, 108, 4, 89),
      (21, 23, -7, 56, -1, 28),
    ] {
      p.addCurve(to: CGPoint(x: x, y: y), control1: CGPoint(x: a, y: b),
                 control2: CGPoint(x: c, y: d))
    }
    return p.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY)
        .scaledBy(x: rect.width / 112, y: rect.height / 110))
  }
}

private struct Pointer: Shape {
  func path(in rect: CGRect) -> Path {
    var p = Path()
    p.move(to: CGPoint(x: 1, y: 9))
    p.addCurve(to: CGPoint(x: 10, y: 1), control1: CGPoint(x: -1, y: 3),
               control2: CGPoint(x: 4, y: -1))
    p.addLine(to: CGPoint(x: 31, y: 9))
    p.addCurve(to: CGPoint(x: 31, y: 21), control1: CGPoint(x: 37, y: 11),
               control2: CGPoint(x: 37, y: 19))
    p.addLine(to: CGPoint(x: 24, y: 23))
    p.addCurve(to: CGPoint(x: 22, y: 25), control1: CGPoint(x: 23, y: 23),
               control2: CGPoint(x: 22, y: 24))
    p.addLine(to: CGPoint(x: 20, y: 32))
    p.addCurve(to: CGPoint(x: 8, y: 31), control1: CGPoint(x: 18, y: 38),
               control2: CGPoint(x: 10, y: 38))
    p.closeSubpath()
    return p.applying(CGAffineTransform(scaleX: rect.width / 36, y: rect.height / 36))
  }
}

private struct VoiceMark: View {
  @Environment(\.colorScheme) private var appearance
  let light: Double
  let turn: Double
  var body: some View {
    let pale = appearance == .light
    ZStack {
      Petals()
        .fill(LinearGradient(colors: pale ? [
          Color(red: 0.78, green: 0.88, blue: 0.94),
          Color(red: 0.55, green: 0.63, blue: 0.79)
        ] : [Color(red: 0.34, green: 0.45, blue: 0.51),
                                      Color(red: 0.11, green: 0.20, blue: 0.34)],
                             startPoint: .top, endPoint: .bottom))
        .overlay {
          Petals().fill(RadialGradient(colors: [Color(red: 0.09, green: 0.36, blue: 0.82),
                                               Color(red: 0.23, green: 0.63, blue: 0.85),
                                               Color(red: 0.29, green: 0.73, blue: 0.86)],
                                       center: UnitPoint(x: 0.53, y: 0.77),
                                       startRadius: 2, endRadius: 43)).opacity(light)
        }
        .overlay {
          Petals().stroke(pale ? Color(red: 0.91, green: 0.97, blue: 1) : .white.opacity(0.38 + 0.12 * light),
                            lineWidth: 8)
            .blur(radius: 4.8).clipShape(Petals())
        }
        .overlay {
          Petals().stroke(.white.opacity(pale ? 0.86 : 0.4), lineWidth: 1.3)
            .blur(radius: 0.8).clipShape(Petals())
        }
        .overlay { Petals().stroke(pale ? .white.opacity(0.88) : Color.black.opacity(0.60), lineWidth: 0.8) }
        .background {
          Petals().stroke(.black.opacity(pale ? 0.26 : 0.22), lineWidth: 1.2)
        }
        .rotationEffect(.degrees(turn + light * 3))
        .shadow(color: .black.opacity(0.13), radius: 13, y: 3)
      Pointer().fill(Color.black.opacity((pale ? 0.66 : 0.70) - light * 0.08)).frame(width: 18, height: 18)
        .offset(x: 0.7, y: 0.4)
    }.frame(width: 56, height: 55)
  }
}

struct VoiceArtwork: View {
  @Environment(\.colorScheme) private var appearance
  let from: VoiceStatus
  let to: VoiceStatus
  let elapsed: TimeInterval
  static let size = CGSize(width: 509, height: 306)
  static let pillY: CGFloat = 95

  private var mix: CGFloat {
    let t = min(1, max(0, elapsed / 0.30))
    return t * t * (3 - 2 * t)
  }
  private var glass: some View {
    Capsule().fill(Color(white: appearance == .light ? 0.72 : 0.13))
      .overlay(Capsule().strokeBorder(.white.opacity(0.28), lineWidth: 0.8))
      .shadow(color: .black.opacity(0.13), radius: 9, y: 4)
  }
  private func label(_ phase: VoiceStatus.Phase) -> some View {
    Text(phase.rawValue).font(.system(size: 11, weight: .semibold))
      .foregroundStyle(Color(white: appearance == .light ? 0.94 : 0.87)).fixedSize()
  }
  private func caption(_ text: String) -> some View {
    Text(text).font(.system(size: 20, weight: .regular)).tracking(-0.21)
      .lineSpacing(7).foregroundStyle(.white).multilineTextAlignment(.leading)
      .lineLimit(4).fixedSize(horizontal: false, vertical: true)
      .padding(.horizontal, 14).padding(.vertical, 9)
      .background(.black, in: RoundedRectangle(cornerRadius: 21, style: .continuous))
      .shadow(color: .black.opacity(0.11), radius: 7, y: 2)
      .frame(maxWidth: 357, alignment: .leading)
  }
  var body: some View {
    let width = from.phase.width + (to.phase.width - from.phase.width) * mix
    let change = from.phase != to.phase
    let light = (from.bright ? 1 - mix : 0) + (to.bright ? mix : 0)
    let movement = sin(mix * .pi)
    VStack(spacing: 0) {
      ZStack {
        glass.frame(width: width, height: 27)
        ZStack {
          if change && mix < 1 {
            label(from.phase).offset(y: -5 * mix).opacity(1 - mix)
          }
          label(to.phase).offset(y: change ? 5 * (1 - mix) : 0).opacity(change ? mix : 1)
        }.offset(x: -9)
        Circle().fill(.white)
          .overlay(RoundedRectangle(cornerRadius: 1.4).fill(Color(white: appearance == .light ? 0.71 : 0.13))
            .frame(width: 6, height: 6))
          .frame(width: 16, height: 16).offset(x: width / 2 - 14.5)
      }.position(x: Self.size.width / 2, y: Self.pillY)
    }
    .overlay(alignment: .top) {
      VoiceMark(light: light, turn: movement * 3 * (to.bright ? 1 : -1))
        .scaleEffect(1 + 0.035 * movement).offset(y: 32.5)
    }
    .overlay(alignment: .top) {
      if to.slowConnection {
        HStack(spacing: 5) {
          Image(systemName: "wifi.exclamationmark").opacity(0.65)
          Text("Slow connection")
        }.font(.system(size: 11, weight: .semibold))
          .foregroundStyle(Color(white: 0.85)).frame(width: 126, height: 27)
          .background(glass).opacity(from.slowConnection ? 1 : mix).offset(y: 115.5)
      }
    }
    .overlay(alignment: .top) {
      if !to.caption.isEmpty {
        let show = from.caption.isEmpty ? mix : 1
        caption(to.caption).opacity(show).offset(y: 158.5 + 5 * (1 - show))
      }
    }
    .frame(width: Self.size.width, height: Self.size.height)
  }
}

private struct Transition: View {
  let old, new: VoiceStatus
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  private let start = Date()
  var body: some View {
    let animate = old.phase != new.phase || old.bright != new.bright ||
      old.caption.isEmpty != new.caption.isEmpty || old.slowConnection != new.slowConnection
    if reduceMotion || !animate {
      VoiceArtwork(from: new, to: new, elapsed: 1)
    } else {
      // A finite schedule leaves no timer ticking while the microphone waits.
      let frames = (0...19).map { start.addingTimeInterval(Double($0) / 60) }
      TimelineView(.explicit(frames)) { tick in
        VoiceArtwork(from: old, to: new, elapsed: tick.date.timeIntervalSince(start))
      }
    }
  }
}

@MainActor
final class VoiceOverlay {
  private(set) var status: VoiceStatus?
  private var display: NSHostingView<Transition>?
  private var dismiss: Task<Void, Never>?
  private var reply = ""
  private var slow = false
  private var mute: (() -> Void)?
  private lazy var artwork = panel(VoiceArtwork.size)
  private lazy var control = panel(CGSize(width: 20, height: 20))
  private(set) lazy var stop = NSButton(title: "", target: self, action: #selector(stopListening))

  private func panel(_ size: CGSize) -> NSPanel {
    let window = NSPanel(contentRect: CGRect(origin: .zero, size: size),
                         styleMask: [.borderless, .nonactivatingPanel],
                         backing: .buffered, defer: false)
    window.isOpaque = false
    window.backgroundColor = .clear
    window.hasShadow = false
    window.level = .statusBar
    window.hidesOnDeactivate = false
    window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
    window.sharingType = .none
    return window
  }

  // The artwork passes clicks through to other apps. Only the small stop
  // target gets a mouse surface, and it never makes Hush the active app.
  func show(_ desk: Desk) {
    prepare(desk)
    artwork.orderFrontRegardless()
    control.orderFrontRegardless()
  }

  func prepare(_ desk: Desk) {
    mute = { [weak desk] in desk?.mute() }
    artwork.ignoresMouseEvents = true
    control.backgroundColor = NSColor.white.withAlphaComponent(0.01)
    stop.setAccessibilityLabel("Mute microphone")
    stop.isBordered = false
    stop.focusRingType = .none
    control.contentView = stop
    NotificationCenter.default.addObserver(
      self, selector: #selector(place), name: NSApplication.didChangeScreenParametersNotification,
      object: nil)
    refresh(desk)
  }

  @objc private func stopListening() { mute?() }

  @objc private func place() {
    guard let screen = NSScreen.screens.first, let status else { return }
    let center = screen.frame.midX
    let top = screen.frame.maxY - max(5, screen.safeAreaInsets.top - 25)
    artwork.setFrameTopLeftPoint(CGPoint(x: center - VoiceArtwork.size.width / 2, y: top))
    control.setFrameTopLeftPoint(CGPoint(x: center + status.phase.width / 2 - 24.5,
                                         y: top - VoiceArtwork.pillY + 10))
  }

  func hide() {
    guard status != nil else { return }
    NotificationCenter.default.removeObserver(self)
    control.orderOut(nil)
    artwork.orderOut(nil)
    artwork.contentView = nil
    display = nil
    status = nil
    mute = nil
    resetCaption()
  }

  private func resetCaption() {
    dismiss?.cancel()
    dismiss = nil
    reply = ""
    slow = false
  }

  func updateJobs(_ desk: Desk, previous: [Job]) {
    guard desk.listening else { return }
    if let job = desk.jobs.last(where: { current in
      ["done", "failed"].contains(current.state) && !current.note.isEmpty &&
      !previous.contains { $0.id == current.id && $0.state == current.state && $0.note == current.note }
    }) {
      resetCaption()
      if job.state == "failed" {
        slow = job.note.localizedCaseInsensitiveContains("connection timed out")
      }
      if desk.captions && !slow { reply = String(job.note.prefix(320)) }
      if !reply.isEmpty || slow {
        dismiss = Task { [weak self, weak desk] in
          // Keep a short answer readable, then clear it even without another turn.
          try? await Task.sleep(for: .seconds(8))
          guard !Task.isCancelled, let self, let desk else { return }
          self.resetCaption()
          self.refresh(desk)
        }
      }
    }
    refresh(desk)
  }

  func refresh(_ desk: Desk) {
    guard mute != nil else { return }
    if !desk.draft.isEmpty || !desk.captions && !reply.isEmpty { resetCaption() }
    let text = desk.captions ? (desk.draft.isEmpty ? reply : String(desk.draft.prefix(320))) : ""
    guard let next = VoiceStatus.current(loading: desk.micBusy, listening: desk.listening,
          jobs: desk.jobs, draft: desk.draft, caption: text, slowConnection: slow) else {
      hide()
      return
    }
    guard next != status else { return }
    let transition = Transition(old: status ?? next, new: next)
    if let display {
      display.rootView = transition
    } else {
      let host = NSHostingView(rootView: transition)
      host.sizingOptions = []
      artwork.contentView = host
      display = host
    }
    status = next
    place()
  }
}
