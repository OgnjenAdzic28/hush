import AppKit
import SwiftUI

struct VoiceStatus: Equatable {
  enum Phase: String {
    case starting = "Starting"
    case listening = "Listening"
    case working = "Working"
    case review = "Review"
    case paused = "Paused"
    case question = "Question"
    case off = "Off"

    var width: CGFloat {
      switch self {
      case .listening: return 89
      case .working: return 84
      case .starting: return 83
      case .review, .paused: return 78
      case .question: return 90
      case .off: return 58
      }
    }
  }

  let phase: Phase
  var speaking = false
  var caption = ""
  /// The caption repeats finished words rather than giving a result.
  var echo = false
  var slowConnection = false

  static func current(loading: Bool, listening: Bool, jobs: [Job], draft: String,
                      caption: String, slowConnection: Bool) -> Self? {
    if loading { return Self(phase: .starting) }
    // Asking for something else passes over an older question.
    let active = jobs.filter { $0.active && (!$0.asking || $0.id == jobs.last?.id) }
    let phase: Phase
    if active.contains(where: { $0.state == "review" }) {
      phase = .review
    } else if active.contains(where: { $0.state != "paused" }) {
      phase = .working
    } else if !listening {
      // With the mic off, stay only for unfinished work or something to read.
      if caption.isEmpty && !slowConnection { return nil }
      phase = .off
    } else if active.contains(where: \.asking) {
      phase = .question
    } else {
      phase = active.isEmpty ? .listening : .paused
    }
    return Self(phase: phase, speaking: !draft.isEmpty, caption: caption,
                slowConnection: slowConnection)
  }

  var bright: Bool { speaking || phase == .working }
}

// Five soft lobes. Only the glass turns, so the cursor stays legible.
private struct GlassBloom: Shape {
  func path(in rect: CGRect) -> Path {
    var p = Path()
    p.move(to: CGPoint(x: 28, y: 1))
    for (x, y, a, b, c, d): (CGFloat, CGFloat, CGFloat, CGFloat, CGFloat, CGFloat) in [
      (41, 10, 36, 1, 39, 7),
      (54, 24, 44, 13, 54, 12),
      (49, 37, 54, 30, 50, 33),
      (38, 53, 48, 42, 49, 50),
      (23, 51, 32, 55, 28, 50),
      (5, 41, 12, 53, 5, 49),
      (4, 29, 5, 35, 6, 34),
      (12, 10, -2, 17, 5, 12),
      (28, 1, 18, 9, 19, 1),
    ] {
      p.addCurve(to: CGPoint(x: x, y: y), control1: CGPoint(x: a, y: b),
                 control2: CGPoint(x: c, y: d))
    }
    return p.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY)
        .scaledBy(x: rect.width / 56, y: rect.height / 55))
  }
}

// Hush's cursor, with the eyes cut out so the color behind them shows through.
private struct HushCursor: Shape {
  let openness: CGFloat

  func path(in rect: CGRect) -> Path {
    var p = Path()
    p.move(to: CGPoint(x: 4.5, y: 1))
    p.addCurve(to: CGPoint(x: 1, y: 3.5), control1: CGPoint(x: 2.8, y: 0),
               control2: CGPoint(x: 0.6, y: 1.6))
    p.addLine(to: CGPoint(x: 3.5, y: 17))
    p.addCurve(to: CGPoint(x: 8.3, y: 18.3), control1: CGPoint(x: 4, y: 19.6),
               control2: CGPoint(x: 6.7, y: 20.2))
    p.addQuadCurve(to: CGPoint(x: 11, y: 18), control: CGPoint(x: 10, y: 16))
    p.addLine(to: CGPoint(x: 14, y: 22.4))
    p.addQuadCurve(to: CGPoint(x: 17.2, y: 23), control: CGPoint(x: 15.3, y: 24.4))
    p.addLine(to: CGPoint(x: 19, y: 21.8))
    p.addQuadCurve(to: CGPoint(x: 19.6, y: 18.6), control: CGPoint(x: 21, y: 20.5))
    p.addLine(to: CGPoint(x: 17.1, y: 15.2))
    p.addQuadCurve(to: CGPoint(x: 18, y: 13.3), control: CGPoint(x: 16.2, y: 13.7))
    p.addCurve(to: CGPoint(x: 18.2, y: 8.8), control1: CGPoint(x: 20.6, y: 12.9),
               control2: CGPoint(x: 20.7, y: 10.1))
    p.closeSubpath()
    let height = 1.1 + 3.5 * openness
    for x: CGFloat in [5.5, 10.7] {
      let eye = CGRect(x: x - 1.55, y: 11.7 - height / 2, width: 3.1, height: height)
      p.addEllipse(in: eye, transform: CGAffineTransform(rotationAngle: -0.17))
    }
    return p.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY)
        .scaledBy(x: rect.width / 21, y: rect.height / 24))
  }
}

// Integrate speed from the last change, so even a short interruption keeps
// both the angle and the velocity continuous. Angles are in degrees.
struct VoiceSpin {
  private(set) var angle: Double
  private var start = 0.0
  private var speed = 0.0
  private var target = 0.0
  private var duration = 0.0

  init(angle: Double = 0) { self.angle = angle }

  func sample(at now: Double) -> (angle: Double, speed: Double) {
    let time = max(0, now - start)
    let t = duration > 0 ? min(1, time / duration) : 1
    let ramp = duration * t
    // Integral of the smoothstep velocity curve through this point in the ramp.
    let distance = speed * ramp + (target - speed) * ramp * t * t * (1 - t / 2)
    return (angle + distance + target * (time - ramp),
            speed + (target - speed) * t * t * (3 - 2 * t))
  }

  mutating func update(_ status: VoiceStatus, at now: Double) {
    let rate = status.speaking ? 90.0 : status.phase == .paused ? 0.0 : 15.0
    guard target != rate else { return }
    let current = sample(at: now)
    angle = current.angle.truncatingRemainder(dividingBy: 360)
    speed = current.speed
    start = now
    duration = rate == 0 ? 0 : rate > speed ? 0.34 : 0.70
    target = rate
  }

  var moving: Bool { target != 0 }
}

// Only the glass needs display ticks. The cursor, controls and transcripts
// stay outside this timeline, and a still frame has no schedule.
private struct RotateGlass: ViewModifier {
  let spin: VoiceSpin

  func body(content: Content) -> some View {
    if spin.moving {
      TimelineView(.animation) { _ in
        content.rotationEffect(.degrees(spin.sample(at: CACurrentMediaTime()).angle))
      }
    } else {
      content.rotationEffect(.degrees(spin.angle))
    }
  }
}

private struct VoiceMark: View {
  @Environment(\.colorScheme) private var appearance
  let light: Double
  let spin: VoiceSpin
  let openness: CGFloat

  var body: some View {
    let pale = appearance == .light
    let bloom = GlassBloom()
    let base = pale ? [
      Color(red: 0.83, green: 0.95, blue: 1),
      Color(red: 0.64, green: 0.69, blue: 0.94)
    ] : [
      Color(red: 0.52, green: 0.75, blue: 0.85),
      Color(red: 0.32, green: 0.32, blue: 0.61)
    ]
    ZStack {
      bloom.fill(LinearGradient(colors: base, startPoint: .topLeading, endPoint: .bottomTrailing))
        .overlay {
          bloom.fill(RadialGradient(colors: [Color(red: 0.30, green: 0.37, blue: 0.96),
                                             Color(red: 0.25, green: 0.68, blue: 1),
                                             Color(red: 0.50, green: 0.96, blue: 0.92)],
                                    center: UnitPoint(x: 0.7, y: 0.85),
                                    startRadius: 4, endRadius: 46)).opacity(light)
        }
        .overlay {
          bloom.stroke(.white.opacity(pale ? 0.82 : 0.52), lineWidth: 8)
            .blur(radius: 4).clipShape(bloom)
        }
        .overlay {
          bloom.stroke(LinearGradient(colors: [.white, .white.opacity(0.24), .white.opacity(0.72)],
                                      startPoint: .topLeading, endPoint: .bottomTrailing),
                       lineWidth: 1.6).clipShape(bloom)
        }
        .overlay { bloom.stroke(.black.opacity(pale ? 0.13 : 0.42), lineWidth: 0.6) }
        .modifier(RotateGlass(spin: spin))
        .shadow(color: .black.opacity(0.13), radius: 12, y: 3)
      HushCursor(openness: openness)
        .fill(Color(red: 0.07, green: 0.10, blue: 0.18), style: FillStyle(eoFill: true))
        .frame(width: 22, height: 25).offset(x: 1, y: 1)
    }.frame(width: 56, height: 55)
  }
}

struct VoiceArtwork: View {
  @Environment(\.colorScheme) private var appearance
  let from: VoiceStatus
  let to: VoiceStatus
  let elapsed: TimeInterval
  var spin = VoiceSpin()
  static let size = CGSize(width: 509, height: 440)
  static let captionY: CGFloat = 121
  static let pillY: CGFloat = 95

  private var mix: CGFloat {
    let t = min(1, max(0, elapsed / 0.30))
    return t * t * (3 - 2 * t)
  }
  private var ink: Color {
    Color(white: appearance == .light ? 0.14 : 0.94)
  }

  private var glass: some View {
    Capsule().fill(Color(white: appearance == .light ? 0.95 : 0.13))
      .overlay(Capsule().strokeBorder(ink.opacity(0.15), lineWidth: 0.8))
      .shadow(color: .black.opacity(0.13), radius: 9, y: 4)
  }
  private func label(_ phase: VoiceStatus.Phase) -> some View {
    Text(phase.rawValue).font(.system(size: 11, weight: .semibold))
      .foregroundStyle(ink).fixedSize()
  }
  private func caption(_ text: String, echo: Bool) -> some View {
    Text(text).font(.system(size: 20, weight: .regular)).tracking(-0.21)
      .lineSpacing(7).foregroundStyle(.white.opacity(echo ? 0.62 : 1)).multilineTextAlignment(.leading)
      .lineLimit(8).fixedSize(horizontal: false, vertical: true)
      .padding(.horizontal, 14).padding(.vertical, 9)
      .background(.black, in: RoundedRectangle(cornerRadius: 21, style: .continuous))
      .shadow(color: .black.opacity(0.11), radius: 7, y: 2)
      .frame(maxWidth: 357)
  }
  var body: some View {
    let width = from.phase.width + (to.phase.width - from.phase.width) * mix
    let change = from.phase != to.phase
    let light = (from.bright ? 1 - mix : 0) + (to.bright ? mix : 0)
    let movement = sin(mix * .pi)
    let resting = (from.phase == .paused ? 1 - mix : 0) + (to.phase == .paused ? mix : 0)
    let blink = change && from.phase != .paused && to.phase == .working ? pow(movement, 6) : 0
    VStack(spacing: 0) {
      ZStack {
        glass.frame(width: width, height: 27)
        ZStack {
          if change && mix < 1 {
            label(from.phase).offset(y: -14 * mix).opacity(1 - mix)
          }
          label(to.phase).offset(y: change ? 14 * (1 - mix) : 0).opacity(change ? mix : 1)
        }.frame(height: 21).clipped().offset(x: -9)
        Circle().fill(ink)
          .overlay(RoundedRectangle(cornerRadius: 1.4).fill(Color(white: appearance == .light ? 0.96 : 0.13))
            .frame(width: 6, height: 6))
          .frame(width: 16, height: 16).offset(x: width / 2 - 14.5)
      }.position(x: Self.size.width / 2, y: Self.pillY)
    }
    .overlay(alignment: .top) {
      VoiceMark(light: light, spin: spin,
                openness: (1 - resting) * (1 - blink))
        .scaleEffect(1 + 0.035 * movement).offset(y: 32.5)
    }
    .overlay(alignment: .top) {
      if to.slowConnection {
        HStack(spacing: 5) {
          Image(systemName: "wifi.exclamationmark").opacity(0.65)
          Text("Slow connection")
        }.font(.system(size: 11, weight: .semibold))
          .foregroundStyle(ink).frame(width: 126, height: 27)
          .background(glass).opacity(from.slowConnection ? 1 : mix).offset(y: 115.5)
      }
    }
    .overlay(alignment: .top) {
      if !to.caption.isEmpty {
        let show = from.caption.isEmpty ? mix : 1
        caption(to.caption, echo: to.echo).opacity(show)
          .offset(y: (to.slowConnection ? 158.5 : Self.captionY) + 5 * (1 - show))
      }
    }
    .frame(width: Self.size.width, height: Self.size.height)
  }
}

private struct Transition: View {
  let old, new: VoiceStatus
  let spin: VoiceSpin
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  private let start = Date()
  var body: some View {
    let animate = old.phase != new.phase || old.bright != new.bright ||
      old.caption.isEmpty != new.caption.isEmpty || old.slowConnection != new.slowConnection
    if reduceMotion || !animate {
      VoiceArtwork(from: new, to: new, elapsed: 1, spin: reduceMotion ? VoiceSpin() : spin)
    } else {
      // Limit label, color and blink transitions to their first 300 ms.
      let frames = (0...19).map { start.addingTimeInterval(Double($0) / 60) }
      TimelineView(.explicit(frames)) { tick in
        VoiceArtwork(from: old, to: new, elapsed: tick.date.timeIntervalSince(start), spin: spin)
      }
    }
  }
}

/// One proposed step under the pill, in full, with the two possible answers.
struct ReviewCard: View {
  let job: Job
  let waiting: Int
  let decide: (Bool) -> Void

  private func button(_ title: String, primary: Bool, _ go: Bool) -> some View {
    Button { decide(go) } label: {
      Text(title).font(.system(size: 13, weight: .semibold))
        .foregroundStyle(primary ? .black : .white)
        .padding(.horizontal, 15).frame(height: 30)
        .background(.white.opacity(primary ? 1 : 0.16), in: Capsule())
        .contentShape(Capsule())
    }.buttonStyle(.plain)
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 5) {
      Text([job.app ?? "Hush", job.window ?? ""].filter { !$0.isEmpty }.joined(separator: " · ")
        + (waiting > 0 ? " · \(waiting) more after this" : ""))
        .font(.system(size: 11, weight: .semibold)).foregroundStyle(.white.opacity(0.6))
        .fixedSize(horizontal: false, vertical: true)
      Text(job.note).font(.system(size: 17)).foregroundStyle(.white).lineSpacing(3)
        .fixedSize(horizontal: false, vertical: true)
      HStack(spacing: 8) {
        Spacer()
        button("Skip", primary: false, false)
        button("Do it", primary: true, true)
      }.padding(.top, 7)
    }
    .padding(.leading, 16).padding([.trailing, .bottom], 12).padding(.top, 12)
    .frame(width: 330)
    .background(.black, in: RoundedRectangle(cornerRadius: 24, style: .continuous))
  }
}

// A background app's panel would otherwise use the first click to take focus.
private final class FirstClickHost: NSHostingView<ReviewCard> {
  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

@MainActor
final class VoiceOverlay {
  private(set) var status: VoiceStatus?
  private(set) var reviewing: Job?
  var speechActivity: Bool?
  private var spin = VoiceSpin()
  private var display: NSHostingView<Transition>?
  private var dismiss: Task<Void, Never>?
  private var forget: Task<Void, Never>?
  /// Results follow the captions setting. Questions and failures always show.
  private var replies = [(text: String, always: Bool)]()
  private var notice = ""
  private var showHeard = false
  private var slow = false
  private weak var desk: Desk?
  private var visible = false
  private var waiting = 0
  private var reviewShown = Date.distantPast
  private lazy var artwork = panel(VoiceArtwork.size)
  private lazy var control = panel(CGSize(width: 20, height: 20))
  private lazy var card = panel(CGSize(width: 330, height: 100))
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
  // target and a review take the mouse, and neither makes Hush the active app.
  func show(_ desk: Desk) {
    visible = true
    prepare(desk)
    guard status != nil else { return }
    artwork.orderFrontRegardless()
    control.orderFrontRegardless()
  }

  func prepare(_ desk: Desk) {
    self.desk = desk
    artwork.ignoresMouseEvents = true
    control.backgroundColor = NSColor.white.withAlphaComponent(0.01)
    stop.isBordered = false
    stop.focusRingType = .none
    control.contentView = stop
    card.setAccessibilityLabel("Hush review")
    NotificationCenter.default.removeObserver(self)
    NotificationCenter.default.addObserver(
      self, selector: #selector(place), name: NSApplication.didChangeScreenParametersNotification,
      object: nil)
    refresh(desk)
  }

  @objc private func stopListening() { desk?.stopFromPill() }

  @objc private func place() {
    guard let screen = NSScreen.screens.first, let status else { return }
    let center = screen.frame.midX
    let top = screen.frame.maxY - max(5, screen.safeAreaInsets.top - 25)
    artwork.setFrameTopLeftPoint(CGPoint(x: center - VoiceArtwork.size.width / 2, y: top))
    control.setFrameTopLeftPoint(CGPoint(x: center + status.phase.width / 2 - 24.5,
                                         y: top - VoiceArtwork.pillY + 10))
    card.setFrameTopLeftPoint(CGPoint(x: center - card.frame.width / 2, y: top - VoiceArtwork.captionY))
  }

  func hide() {
    guard status != nil else { return }
    NotificationCenter.default.removeObserver(self)
    present(nil, waiting: 0)
    control.orderOut(nil)
    artwork.orderOut(nil)
    artwork.contentView = nil
    display = nil
    status = nil
    spin = VoiceSpin()
    speechActivity = nil
    desk = nil
    visible = false
    resetCaption()
  }

  private func resetCaption() {
    dismiss?.cancel()
    dismiss = nil
    replies = []
    notice = ""
    slow = false
  }

  /// Keep a result readable, then clear it even without another turn.
  private func scheduleDismissal(_ desk: Desk) {
    dismiss?.cancel()
    let seconds = max(8, Double((replies.map(\.text) + [notice]).joined().count) / 14)
    dismiss = Task { [weak self, weak desk] in
      try? await Task.sleep(for: .seconds(seconds))
      guard !Task.isCancelled, let self, let desk else { return }
      self.resetCaption()
      self.refresh(desk)
    }
  }

  /// Something the user needs to know, shown even with captions off.
  func notify(_ desk: Desk, _ text: String) {
    showHeard = false
    notice = text
    scheduleDismissal(desk)
    if self.desk == nil { show(desk) } else { refresh(desk) }
  }

  /// Leave the request up until its result, or briefly if it starts no task.
  func keepHeard(_ desk: Desk) {
    showHeard = true
    forget?.cancel()
    forget = Task { [weak self, weak desk] in
      try? await Task.sleep(for: .seconds(2.5))
      guard !Task.isCancelled, let self, let desk else { return }
      self.showHeard = false
      self.refresh(desk)
    }
    refresh(desk)
  }

  func updateJobs(_ desk: Desk, previous: [Job]) {
    let finished = desk.jobs.filter { current in
      ["done", "failed", "paused"].contains(current.state) && !current.note.isEmpty &&
      !previous.contains { $0.id == current.id && $0.state == current.state && $0.note == current.note }
    }
    if !finished.isEmpty {
      notice = ""
      showHeard = false
      for job in finished {
        if job.state == "failed" && job.note.localizedCaseInsensitiveContains("connection timed out") {
          slow = true
        } else {
          // One request can finish several tasks. Show their results together.
          replies = (replies + [(String(job.note.prefix(320)), job.state != "done")]).suffix(3)
        }
      }
      scheduleDismissal(desk)
    }
    // A task resumed from the menu can need the user after the pill has closed.
    if self.desk == nil && desk.jobs.contains(where: { job in
      job.state == "review" || finished.contains { $0.id == job.id && $0.state != "done" }
    }) {
      show(desk)
    } else {
      refresh(desk)
    }
  }

  private func caption(_ desk: Desk) -> (text: String, echo: Bool) {
    if desk.captions && !desk.draft.isEmpty { return (String(desk.draft.prefix(320)), false) }
    if !notice.isEmpty { return (notice, false) }
    let shown = replies.filter { desk.captions || $0.always }.map(\.text)
    if !shown.isEmpty { return (shown.joined(separator: "\n"), false) }
    if let job = desk.jobs.last, job.asking, desk.listening { return (job.note, false) }
    if desk.captions && !desk.heard.isEmpty && (showHeard || desk.jobs.contains(where: \.working)) {
      return (String(desk.heard.prefix(320)), true)
    }
    return ("", false)
  }

  // A review belongs to a finished request, so it steps aside during speech.
  private func present(_ job: Job?, waiting: Int) {
    if let job {
      guard job.id != reviewing?.id || job.note != reviewing?.note ||
        job.window != reviewing?.window || waiting != self.waiting else { return }
      self.waiting = waiting
      reviewShown = Date()
      let host = FirstClickHost(rootView: ReviewCard(job: job, waiting: waiting) { [weak self] go in
        // Ignore a click aimed at whatever was here a moment ago.
        guard let self, let desk = self.desk, Date().timeIntervalSince(self.reviewShown) > 0.4 else { return }
        if go { desk.approve(job.id) } else { desk.skip(job.id) }
      })
      card.setContentSize(host.fittingSize)
      card.contentView = host
      reviewing = job
      place()
      if visible { card.orderFrontRegardless() }
    } else if reviewing != nil {
      reviewing = nil
      card.orderOut(nil)
      card.contentView = nil
    }
  }

  func refresh(_ desk: Desk) {
    guard self.desk != nil else { return }
    if !desk.draft.isEmpty { resetCaption() }
    let reviews = desk.jobs.filter { $0.state == "review" }
    let review = desk.draft.isEmpty ? reviews.first : nil
    let line = review == nil ? caption(desk) : ("", false)
    guard var next = VoiceStatus.current(loading: desk.micBusy, listening: desk.listening,
          jobs: desk.jobs, draft: desk.draft, caption: line.0, slowConnection: slow) else {
      hide()
      return
    }
    next.echo = line.1
    if let speechActivity { next.speaking = speechActivity }
    stop.setAccessibilityLabel(desk.talking ? "Mute microphone" : desk.active > 0 ? "Stop tasks" : "Close")
    if next != status {
      spin.update(next, at: CACurrentMediaTime())
      let transition = Transition(old: status ?? next, new: next, spin: spin)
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
    present(review, waiting: reviews.count - 1)
  }
}
