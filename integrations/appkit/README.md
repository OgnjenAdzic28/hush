# Background hover in an AppKit view

I found that a covered AppKit window can receive a Hush mouse move while
its view gets no callback. If you maintain the app, add [HushHover.swift](HushHover.swift)
to its target and call it from your window subclass.

```swift
override func sendEvent(_ event: NSEvent) {
    if HushHover.deliver(event, to: canvas) { return }
    super.sendEvent(event)
}
```

The canvas must own a tracking area with `.activeAlways` and `.mouseMoved`
and implement `mouseMoved(with:)`. The helper consumes a marked move only if
that exact view wins hit testing in a non-key window and the point lies
within its visible tracking area. The early return prevents duplicate
delivery. All other events follow the normal AppKit path.

The marker identifies a kind of input. Any process can set it, so never use
it to authorize actions. This helper does not generate enter or exit events,
install hooks in other apps or change how an unmodified app handles hover.

Run `scripts/live live_appkit_hover` with permission for a disposable app.
It checks two moves inside the area and one outside, plus activation,
key-window and mouse-down state. The separate `scripts/live background`
benchmark uses an unmodified app.
