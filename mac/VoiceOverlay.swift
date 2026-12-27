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
  }

  let phase: Phase
  var speaking = false
  var caption = ""
  var slowConnection = false
  var showsReview = false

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
    let resting = status.phase == .paused || status.phase == .off
    let rate = status.speaking ? 90.0 : resting ? 0.0 : 15.0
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

private struct Transition: View {
  let sequence: VoiceSequence
  let spin: VoiceSpin
  @Environment(\.accessibilityReduceMotion) private var reduceMotion

  var body: some View {
    if reduceMotion {
      VoiceArtwork(sequence: sequence, now: sequence.start + 1)
    } else {
      // Only the small activity indicator needs ticks after the reveal.
      let duration = sequence.detailsStart - sequence.start + VoiceReveal.entry + 0.10
      let end = Int(ceil(duration * 120))
      let frames = (0...end).map {
        Date(timeIntervalSinceReferenceDate: sequence.start + Double($0) / 120)
      }
      TimelineView(.explicit(frames)) { tick in
        VoiceArtwork(sequence: sequence, now: tick.date.timeIntervalSinceReferenceDate, spin: spin)
      }
    }
  }
}

private struct VoiceSurface<Content: View>: View {
  var content: Content
  var closing = false
  var didClose: () -> Void = {}
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @State private var shown = false

  var body: some View {
    content
      .modifier(VoiceReveal(progress: reduceMotion || shown ? 1 : 0))
      .allowsHitTesting(!closing)
      .onChange(of: closing, initial: true) { _, leaving in
        let duration = leaving ? VoiceReveal.exit : VoiceReveal.entry
        let curve = Animation.timingCurve(1.0 / 3, leaving ? 0 : 1, 2.0 / 3, 1, duration: duration)
        withAnimation(reduceMotion ? nil : curve, completionCriteria: .removed) {
          shown = !leaving
        } completion: {
          if leaving { didClose() }
        }
      }
  }
}

// A background app's panel would otherwise use the first click to take focus.
private final class FirstClickHost: NSHostingView<VoiceSurface<ReviewCard>> {
  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

@MainActor
final class VoiceOverlay {
  private(set) var status: VoiceStatus?
  private(set) var reviewing: Job?
  var speechActivity: Bool?
  private var spin = VoiceSpin()
  private var display: NSHostingView<VoiceSurface<Transition>>?
  private weak var reviewHost: FirstClickHost?
  private var dismiss: Task<Void, Never>?
  /// Results follow the captions setting. Questions and failures always show.
  private var replies = [(text: String, always: Bool)]()
  private var notice = ""
  private var slow = false
  private weak var desk: Desk?
  private var visible = false
  private var waiting = 0
  private var reviewShown = Date.distantPast
  private lazy var artwork = panel(VoiceArtwork.size)
  private lazy var control = panel(VoiceArtwork.stopFrame.size)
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
    guard let screen = NSScreen.screens.first, status != nil else { return }
    let center = screen.frame.midX
    let top = screen.frame.maxY - max(5, screen.safeAreaInsets.top - 25)
    let left = center - VoiceArtwork.size.width / 2
    artwork.setFrameTopLeftPoint(CGPoint(x: left, y: top))
    let target = VoiceArtwork.stopFrame
    control.setFrameTopLeftPoint(CGPoint(x: left + target.minX, y: top - target.minY))
    card.setFrameTopLeftPoint(CGPoint(x: center - card.frame.width / 2, y: top - VoiceArtwork.captionY))
  }

  // Stop intercepting clicks immediately. A replacement can take this
  // panel before the animation finishes, so only retire the original host.
  private func withdraw<Content>(_ panel: NSPanel, _ host: NSHostingView<VoiceSurface<Content>>?) {
    panel.ignoresMouseEvents = true
    guard let host, panel.isVisible else {
      panel.orderOut(nil)
      panel.contentView = nil
      return
    }
    var surface = host.rootView
    surface.closing = true
    surface.didClose = { [weak panel, weak host] in
      guard let panel, let host, panel.contentView === host else { return }
      panel.orderOut(nil)
      panel.contentView = nil
    }
    host.rootView = surface
  }

  func hide() {
    guard status != nil else { return }
    NotificationCenter.default.removeObserver(self)
    present(nil, waiting: 0)
    control.orderOut(nil)
    withdraw(artwork, display)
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
    notice = text
    scheduleDismissal(desk)
    if self.desk == nil { show(desk) } else { refresh(desk) }
  }

  func beginRequest() { resetCaption() }

  func updateJobs(_ desk: Desk, previous: [Job]) {
    let finished = desk.jobs.filter { current in
      ["done", "failed", "paused"].contains(current.state) && !current.note.isEmpty &&
      !previous.contains { $0.id == current.id && $0.state == current.state && $0.note == current.note }
    }
    if !finished.isEmpty {
      notice = ""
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

  private func caption(_ desk: Desk) -> String {
    if !notice.isEmpty { return notice }
    guard desk.draft.isEmpty else { return "" }
    let shown = replies.filter { desk.captions || $0.always }.map(\.text)
    if !shown.isEmpty { return shown.joined(separator: "\n") }
    if let job = desk.jobs.last, job.asking, desk.listening { return job.note }
    return ""
  }

  // A review belongs to a finished request, so it steps aside during speech.
  private func present(_ job: Job?, waiting: Int) {
    if let job {
      guard job.id != reviewing?.id || job.note != reviewing?.note ||
        job.window != reviewing?.window || waiting != self.waiting else { return }
      self.waiting = waiting
      reviewShown = Date()
      let review = ReviewCard(job: job, waiting: waiting) { [weak self] go in
        // Ignore a click aimed at whatever was here a moment ago.
        guard let self, let desk = self.desk, self.reviewing?.id == job.id,
              Date().timeIntervalSince(self.reviewShown) > 0.4 else { return }
        if go { desk.approve(job.id) } else { desk.skip(job.id) }
      }
      let host = FirstClickHost(rootView: VoiceSurface(content: review))
      card.ignoresMouseEvents = false
      card.setContentSize(host.fittingSize)
      card.contentView = host
      reviewHost = host
      reviewing = job
      place()
      if visible { card.orderFrontRegardless() }
    } else if reviewing != nil {
      reviewing = nil
      withdraw(card, reviewHost)
      reviewHost = nil
    }
  }

  func refresh(_ desk: Desk) {
    guard self.desk != nil else { return }
    let reviews = desk.jobs.filter { $0.state == "review" }
    let review = desk.draft.isEmpty ? reviews.first : nil
    let line = review == nil ? caption(desk) : ""
    guard var next = VoiceStatus.current(loading: desk.micBusy, listening: desk.listening,
          jobs: desk.jobs, draft: desk.draft, caption: line, slowConnection: review == nil && slow) else {
      hide()
      return
    }
    next.showsReview = review != nil
    if let speechActivity { next.speaking = speechActivity }
    stop.setAccessibilityLabel(desk.talking ? "Mute microphone" : desk.active > 0 ? "Stop tasks" : "Close")
    if next != status {
      spin.update(next, at: CACurrentMediaTime())
      let sequence = VoiceSequence(next, after: display?.rootView.content.sequence,
                                   at: Date.timeIntervalSinceReferenceDate)
      let transition = Transition(sequence: sequence, spin: spin)
      if let display {
        display.rootView.content = transition
      } else {
        let host = NSHostingView(rootView: VoiceSurface(content: transition))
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
