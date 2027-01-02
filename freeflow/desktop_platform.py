"""Non-Windows desktop adapters. Never request root or bypass OS permissions."""
from __future__ import annotations

import os
import sys


def x11_available() -> bool:
    # XWayland is not a global desktop input interface. Crostini forwards only
    # its Linux windows; a native ChromeOS window must not be targeted.
    return bool(os.environ.get("DISPLAY")) and os.environ.get("XDG_SESSION_TYPE") != "wayland" and not os.environ.get("WAYLAND_DISPLAY")


def require_input_access() -> None:
    if sys.platform == "darwin":
        import Quartz
        if not Quartz.AXIsProcessTrusted():
            raise RuntimeError("Allow Accessibility access in macOS Privacy & Security, then restart the app.")
    elif sys.platform.startswith("linux"):
        if not x11_available():
            raise RuntimeError("Global shortcuts require an X11 session. Use the microphone button and copy from History on Wayland or ChromeOS.")
    else:
        raise RuntimeError("Desktop input is unavailable on this platform.")


def foreground() -> tuple[str, str, int]:
    """The active application's name, title and window ID; unknown fails closed."""
    if sys.platform == "darwin":
        from AppKit import NSWorkspace
        import Quartz
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return "", "", 0
        name = str(app.localizedName() or "")
        pid = int(app.processIdentifier())
        windows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID) or []
        for win in windows:
            if win.get("kCGWindowOwnerPID") == pid and win.get("kCGWindowLayer") == 0:
                return name, str(win.get("kCGWindowName") or ""), int(win.get("kCGWindowNumber") or 0)
        return name, "", 0
    if sys.platform.startswith("linux") and x11_available():
        from Xlib import X, display
        d = display.Display()
        try:
            active = d.screen().root.get_full_property(d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
            if active is None or not len(active.value) or not active.value[0]:
                return "", "", 0
            window = d.create_resource_object("window", int(active.value[0]))
            classes = window.get_wm_class() or ()
            name = classes[-1] if classes else ""
            title = window.get_wm_name() or ""
            if isinstance(title, bytes):
                title = title.decode("utf-8", errors="replace")
            return name, str(title), int(window.id)
        finally:
            d.close()
    return "", "", 0


def type_text(text: str) -> None:
    require_input_access()
    from pynput.keyboard import Controller
    Controller().type(text)
