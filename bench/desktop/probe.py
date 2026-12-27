"""Only use after the guest and target have been verified. No raw trace leaves the VM."""

import subprocess


def waiting(pid, root):
    path = root / f"blocked-{pid}.txt"
    try:
        result = subprocess.run(
            ["/usr/bin/sample", pid, "1", "10", "-file", path], capture_output=True, timeout=6
        )
        if result.returncode or not path.is_file():
            return ["unavailable"]
        text = path.read_text(errors="replace").partition("Call graph:")[2].partition("Total number")[0]
        # Report only standard framework symbols on the main thread.
        first = text.split("Thread_")[1] if "Thread_" in text else text[:5000]
        return [
            label
            for label in (
                "NSApplicationMain",
                "finishLaunching",
                "NSApplication run",
                "mach_msg",
                "dispatch_sync",
                "XPC",
                "dispatch_mach",
                "NSAppKit",
                "runModal",
                "NSDocument",
                "NSOpenPanel",
                "xpc_connection_send_message_with_reply_sync",
                "NSAlert",
                "NSWindow",
                "CFRunLoop",
                "dyld",
                "Sandbox",
                "accessibility",
                "AXUIElement",
                "TCC",
                "Security",
                "Metal",
                "dispatch_semaphore",
                "dispatch_group",
                "CGS",
                "CoreGraphics",
                "CoreServices",
                "LaunchServices",
                "RunningBoard",
                "MTL",
                "AppKit",
                "CoreData",
                "CoreAudio",
                "SwiftUI",
                "QuartzCore",
                "NSFile",
                "HIServices",
                "ApplicationServices",
                "com.apple.main-thread",
                "pthread_cond_wait",
            )
            if label.lower() in first.lower()
        ]
    except (OSError, subprocess.TimeoutExpired):
        return ["unavailable"]
    finally:
        path.unlink(missing_ok=True)
