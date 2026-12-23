# Background hover in an AppKit view

On macOS 27, the Hush daemon and MCP server can deliver a single hover
to a covered AppKit view without changes to the app. Use the same running
server to open the app and send the hover. I tested this on macOS 27.2.

Hush measures tracking IDs around launch using invisible windows of
its own. It infers the first window's tracking region from the order in
which macOS assigns IDs. This depends on undocumented behavior. Hush sends
an enter, one move and an exit to the target process. AppKit decides which
views receive them.

Already running apps, additional windows and launches where Hush cannot
isolate the first window keep the usual mouse move. The window can receive
that move even when its view gets no callback.

## Optional helper for app authors

For those cases you can add [HushHover.swift](HushHover.swift) to the app
and call it from your window subclass.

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
