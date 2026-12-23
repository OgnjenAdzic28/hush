# Background hover in an AppKit view

On macOS 27, open the app with `hush open`. You can then hover over its
first window from another session, a fresh daemon or a one-shot command.
The app needs no changes. I tested this on macOS 27.2.

Hush creates invisible windows of its own before and after launch to
measure how macOS assigns tracking IDs. Concurrent Hush launches take
turns measuring so they don't mix up their results. Hush reserves two
seconds for a launch and waits up to three seconds to start measuring.
It continues to check slow starters for ten seconds, rejecting measurements
that overlap other allocations. This depends on undocumented behavior.
Hush sends an enter, one move and an exit to the target process. AppKit
decides which views receive them.

A private temporary file holds up to 64 measurements. Each is valid only
for the same process, start time and window. Hush skips the extra events
for foreground apps. When Hush missed the launch, the measurements are
ambiguous or the window is new, Hush sends the ordinary mouse move. The
window can receive that move even when the view gets no callback.

Run `scripts/live live_native_hover` with permission for four disposable
apps, including one that creates no window. It checks simultaneous opens,
later connections from a different process and moves outside the view.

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
