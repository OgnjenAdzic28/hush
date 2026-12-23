import AppKit

/// Call from your window's sendEvent before super. Only opt in views that
/// already handle mouseMoved in an activeAlways tracking area they own.
@MainActor
public enum HushHover {
    public static func deliver(_ event: NSEvent, to view: NSView) -> Bool {
        guard event.type == .mouseMoved,
              event.cgEvent?.getIntegerValueField(.eventSourceUserData) == 0x4855_5348,
              let window = view.window, event.window === window,
              !window.isKeyWindow, !view.isHiddenOrHasHiddenAncestor,
              let content = window.contentView else { return false }

        let point = view.convert(event.locationInWindow, from: nil)
        let hit = content.superview?.convert(event.locationInWindow, from: nil) ?? event.locationInWindow
        guard view.visibleRect.contains(point), content.hitTest(hit) === view else { return false }
        for area in view.trackingAreas where area.owner === view {
            let options = area.options
            guard options.contains([.mouseMoved, .activeAlways]),
                  options.contains(.inVisibleRect) || area.rect.contains(point) else { continue }
            view.mouseMoved(with: event)
            return true
        }
        return false
    }
}
