import SwiftUI

extension Color {
  static let voiceAccent = Color(red: 0.48, green: 0.32, blue: 0.21)
  fileprivate static let espresso = Color(red: 0.17, green: 0.12, blue: 0.09)
  fileprivate static let cream = Color(red: 1, green: 0.97, blue: 0.91)
}

// Use opaque surfaces on older Macs and when transparency is disabled.
private struct VoiceGlass<S: Shape>: ViewModifier {
  @Environment(\.accessibilityReduceTransparency) private var opaque
  @Environment(\.colorScheme) private var scheme
  let shape: S

  func body(content: Content) -> some View {
    let tint: Color = scheme == .dark ? .espresso : .cream
    let ink: Color = scheme == .dark ? .cream : .espresso
    if #available(macOS 26, *), !opaque {
      content.foregroundStyle(ink)
        .glassEffect(.regular.tint(tint.opacity(0.36)), in: shape)
    } else {
      content.foregroundStyle(ink)
        .background {
          shape.fill(tint)
            .shadow(color: .black.opacity(0.14), radius: 9, y: 4)
            .overlay { shape.stroke(ink.opacity(0.16), lineWidth: 1) }
        }
    }
  }
}

// Same 1024-point artwork as Hush.icon. Keep the eyes separate for blinking.
private struct Pointer: Shape {
  func path(in rect: CGRect) -> Path {
    var p = Path()
    p.move(to: CGPoint(x: 340, y: 167))
    p.addCurve(to: CGPoint(x: 187, y: 284), control1: CGPoint(x: 240, y: 121),
               control2: CGPoint(x: 168, y: 179))
    p.addLine(to: CGPoint(x: 261, y: 692))
    p.addCurve(to: CGPoint(x: 429, y: 740), control1: CGPoint(x: 278, y: 787),
               control2: CGPoint(x: 364, y: 809))
    p.addLine(to: CGPoint(x: 458, y: 709))
    p.addCurve(to: CGPoint(x: 516, y: 718), control1: CGPoint(x: 478, y: 688),
               control2: CGPoint(x: 499, y: 692))
    p.addLine(to: CGPoint(x: 592, y: 829))
    p.addCurve(to: CGPoint(x: 718, y: 850), control1: CGPoint(x: 622, y: 873),
               control2: CGPoint(x: 668, y: 883))
    p.addLine(to: CGPoint(x: 765, y: 819))
    p.addCurve(to: CGPoint(x: 789, y: 691), control1: CGPoint(x: 814, y: 787),
               control2: CGPoint(x: 823, y: 738))
    p.addLine(to: CGPoint(x: 710, y: 583))
    p.addCurve(to: CGPoint(x: 730, y: 530), control1: CGPoint(x: 691, y: 557),
               control2: CGPoint(x: 699, y: 539))
    p.addLine(to: CGPoint(x: 776, y: 517))
    p.addCurve(to: CGPoint(x: 792, y: 375), control1: CGPoint(x: 865, y: 492),
               control2: CGPoint(x: 881, y: 416))
    p.closeSubpath()
    return p.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY)
        .scaledBy(x: rect.width / 1024, y: rect.height / 1024))
  }
}

private struct VoiceMark: View {
  let openness: CGFloat

  var body: some View {
    ZStack {
      Pointer()
        .fill(Color.espresso
          .shadow(.inner(color: .cream.opacity(0.6), radius: 1.2, x: 0.6, y: 1))
          .shadow(.inner(color: .orange.opacity(0.40), radius: 1.6, y: -1.4)))
        .shadow(color: .espresso.opacity(0.32), radius: 1, y: 1.4)
      Ellipse().fill(.white).frame(width: 3.7, height: 1 + 5.6 * openness)
        .rotationEffect(.degrees(-16)).offset(x: -4)
      Ellipse().fill(.white).frame(width: 4.2, height: 1 + 6.4 * openness)
        .rotationEffect(.degrees(-6)).offset(x: 1.9, y: -1.25)
    }.frame(width: 36, height: 36)
  }
}

private struct Activity: View {
  let phase: VoiceStatus.Phase
  let angle: Double
  let speech: CGFloat
  @Environment(\.colorScheme) private var scheme

  private var ink: Color {
    scheme == .dark ? Color(red: 0.93, green: 0.78, blue: 0.62) : .voiceAccent
  }

  // The detector reports speech, not individual audio samples.
  private var bars: some View {
    HStack(spacing: 2) {
      ForEach(0..<7) { i in
        let wave = sin(angle * .pi / 30 + Double(i) * 1.2)
        let pulse = cos(angle * .pi / 18 - Double(i) * 0.8)
        let peak = Double(4 - abs(i - 3))
        let height = 3 + peak * (0.7 + speech * (2.4 + 1.3 * wave + 0.8 * pulse))
        Capsule().frame(width: 2.5, height: height)
      }
    }
  }

  private var dots: some View {
    HStack(spacing: 4) {
      ForEach(0..<3) { i in
        let lift = max(0, sin(angle * .pi / 9 - Double(i) * 1.05))
        Circle().frame(width: 4.5, height: 4.5)
          .opacity(0.48 + 0.52 * lift).offset(y: 1.5 - 4 * lift)
      }
    }
  }

  var body: some View {
    Group {
      switch phase {
      case .listening: bars
      case .working, .starting: dots
      case .paused: Image(systemName: "pause.fill")
      case .question: Image(systemName: "questionmark.bubble.fill")
      case .review: Image(systemName: "checklist")
      case .off: Image(systemName: "mic.slash.fill")
      }
    }
    .frame(width: 30, height: 24)
    .foregroundStyle(ink)
    .font(.system(size: 14, weight: .semibold))
  }
}

// Tick just the highlight and activity indicator. Frozen renders and
// Reduce Motion never schedule a frame.
private struct Motion: View {
  let spin: VoiceSpin
  let from, to: VoiceStatus.Phase
  let mix: CGFloat
  let speech: CGFloat

  private func frame(_ angle: Double) -> some View {
    ZStack {
      Circle()
        .fill(LinearGradient(colors: [.cream, Color(red: 0.79, green: 0.68, blue: 0.56)],
                             startPoint: .top, endPoint: .bottom))
        .overlay { Circle().strokeBorder(.white.opacity(0.6), lineWidth: 0.7) }
        .rotationEffect(.degrees(angle))
        .frame(width: 38, height: 38)
        .offset(x: -74)
      Activity(phase: mix < 0.5 ? from : to, angle: angle, speech: speech)
        .scaleEffect(from == to ? 1 : 1 - 0.25 * sin(mix * .pi))
        .opacity(from == to ? 1 : abs(1 - 2 * mix))
        .offset(x: 36)
    }
  }

  var body: some View {
    if spin.moving {
      TimelineView(.animation) { _ in
        frame(spin.sample(at: CACurrentMediaTime()).angle)
      }
    } else {
      frame(spin.angle)
    }
  }
}

struct VoiceArtwork: View {
  let from: VoiceStatus
  let to: VoiceStatus
  let elapsed: TimeInterval
  var spin = VoiceSpin()
  static let size = CGSize(width: 509, height: 440)
  static let captionY: CGFloat = 92
  private static let pillY: CGFloat = 58
  // The artwork and its separate, nonactivating click target share a frame.
  static let stopFrame = CGRect(x: size.width / 2 + 60, y: pillY - 14, width: 28, height: 28)

  private var mix: CGFloat {
    let t = min(1, max(0, elapsed / 0.30))
    return t * t * (3 - 2 * t)
  }

  private func label(_ phase: VoiceStatus.Phase) -> some View {
    Text(phase.rawValue).font(.system(size: 13, weight: .semibold, design: .rounded))
      .fixedSize()
  }

  private func reply(_ text: String, progress: CGFloat) -> some View {
    let shape = RoundedRectangle(cornerRadius: 20, style: .continuous)
    return Text(text).font(.system(size: 16, weight: .medium)).tracking(-0.16)
      .lineSpacing(4).multilineTextAlignment(.leading)
      .lineLimit(9).fixedSize(horizontal: false, vertical: true)
      .padding(.horizontal, 16).padding(.vertical, 12)
      .modifier(VoiceGlass(shape: shape))
      .frame(maxWidth: 357)
      .scaleEffect(0.94 + progress * 0.06, anchor: .top)
      .opacity(progress)
  }

  private var capsule: some View {
    let change = from.phase != to.phase
    let speech = (from.speaking ? 1 - mix : 0) + (to.speaking ? mix : 0)
    let resting = (from.phase == .paused ? 1 - mix : 0) + (to.phase == .paused ? mix : 0)
    let blink = change && to.phase == .working ? pow(sin(mix * .pi), 6) : 0
    return ZStack {
      Motion(spin: spin, from: from.speaking ? .listening : from.phase,
             to: to.speaking ? .listening : to.phase, mix: mix, speech: speech)
      VoiceMark(openness: (1 - resting) * (1 - blink))
        .scaleEffect(1 + 0.04 * speech).offset(x: -74)
      ZStack(alignment: .leading) {
        if change && mix < 1 {
          label(from.phase).offset(y: -12 * mix).blur(radius: 3 * mix)
            .opacity(max(0, 1 - mix * 1.6))
        }
        let remaining = change ? 1 - mix : 0
        label(to.phase).offset(y: 12 * remaining).blur(radius: 3 * remaining)
          .opacity(max(0, 1 - remaining * 1.6))
      }.frame(width: 66, height: 20, alignment: .leading).offset(x: -14)
      Circle().frame(width: Self.stopFrame.width, height: Self.stopFrame.height)
        .overlay {
          RoundedRectangle(cornerRadius: 2.4, style: .continuous)
            .frame(width: 10, height: 10).blendMode(.destinationOut)
        }
        .compositingGroup()
        .offset(x: Self.stopFrame.midX - Self.size.width / 2)
    }
    .frame(width: 196, height: 48)
    .modifier(VoiceGlass(shape: Capsule()))
  }

  var body: some View {
    Color.clear.frame(width: Self.size.width, height: Self.size.height)
      .overlay { capsule.position(x: Self.size.width / 2, y: Self.pillY) }
      .overlay(alignment: .top) {
        if to.slowConnection {
          HStack(spacing: 5) {
            Image(systemName: "wifi.exclamationmark").opacity(0.65)
            Text("Slow connection")
          }.font(.system(size: 11, weight: .semibold))
            .frame(width: 126, height: 27)
            .modifier(VoiceGlass(shape: Capsule()))
            .opacity(from.slowConnection ? 1 : mix).offset(y: Self.captionY)
        }
      }
      .overlay(alignment: .top) {
        if !from.caption.isEmpty && from.caption != to.caption && mix < 1 && to.phase != .review {
          reply(from.caption, progress: 1 - mix)
            .offset(y: Self.captionY + (from.slowConnection ? 37 : 0) - 8 * mix)
        }
        if !to.caption.isEmpty {
          let show = from.caption == to.caption ? 1 : mix
          reply(to.caption, progress: show)
            .offset(y: Self.captionY + (to.slowConnection ? 37 : 0) - 9 * (1 - show))
        }
      }
  }
}

/// One proposed step under the pill, in full, with the two possible answers.
struct ReviewCard: View {
  @Environment(\.accessibilityReduceTransparency) private var opaque
  let job: Job
  let waiting: Int
  let decide: (Bool) -> Void

  @ViewBuilder
  private var actions: some View {
    let skip = Button("Skip") { decide(false) }
    let approve = Button("Do it") { decide(true) }.tint(Color.voiceAccent)
    if #available(macOS 26, *), !opaque {
      skip.buttonStyle(.glass)
      approve.buttonStyle(.glassProminent)
    } else {
      skip.buttonStyle(.bordered)
      approve.buttonStyle(.borderedProminent)
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 5) {
      Text([job.app ?? "Hush", job.window ?? ""].filter { !$0.isEmpty }.joined(separator: " · ")
        + (waiting > 0 ? " · \(waiting) more after this" : ""))
        .font(.system(size: 12, weight: .semibold)).foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)
      Text(job.note).font(.system(size: 16, weight: .medium)).lineSpacing(3)
        .fixedSize(horizontal: false, vertical: true)
      HStack(spacing: 8) {
        Spacer()
        actions
      }.controlSize(.large).padding(.top, 7)
    }
    .padding(.leading, 18).padding([.trailing, .bottom], 12).padding(.top, 16)
    .frame(width: 330)
    .modifier(VoiceGlass(shape: RoundedRectangle(cornerRadius: 24, style: .continuous)))
  }
}
