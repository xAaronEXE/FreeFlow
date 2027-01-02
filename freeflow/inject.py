"""Insert text into the focused Windows app.

Order: clipboard paste (saves and restores clipboard text), with a fallback to
Unicode typing. No fake shortcuts are sent for the text itself: one paste, or
Unicode characters through SendInput. Elevation note: Windows blocks SendInput
from a normal app into an elevated (admin) window.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from typing import Any

from .models import Context, InsertResult

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
VK_CONTROL = 0x11
VK_RETURN = 0x0D
VK_V = 0x56
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

if IS_WINDOWS:
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.EmptyClipboard.restype = wintypes.BOOL
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = ctypes.c_void_p
    _user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
    _user32.EnumClipboardFormats.restype = wintypes.UINT
    _user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    _user32.SetClipboardData.restype = ctypes.c_void_p
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = ctypes.c_void_p
    _kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL
    _kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalFree.restype = ctypes.c_void_p

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT
    _user32.GetForegroundWindow.restype = wintypes.HWND


def _open_clipboard(retries: int = 20) -> bool:
    for _ in range(retries):
        if _user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def clipboard_accessible() -> bool:
    if not IS_WINDOWS:
        return False
    if not _open_clipboard(5):
        return False
    try:
        return True
    finally:
        _user32.CloseClipboard()


_TEXT_FORMATS = {1, 7, 13, 16}  # TEXT, OEMTEXT, UNICODETEXT, LOCALE


def clipboard_has_non_text() -> bool:
    """True when the clipboard holds images, files or other non-text formats.

    Returns True when the clipboard cannot be opened, so callers err on the safe
    side instead of replacing unknown content.
    """
    if not IS_WINDOWS:
        return False
    if not _open_clipboard(5):
        return True
    try:
        fmt = 0
        while True:
            fmt = int(_user32.EnumClipboardFormats(fmt) or 0)
            if fmt == 0:
                return False
            if fmt not in _TEXT_FORMATS:
                return True
    finally:
        _user32.CloseClipboard()


def get_clipboard_text() -> str | None:
    if not IS_WINDOWS:
        return None
    if not _open_clipboard():
        return None
    try:
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        _user32.CloseClipboard()


def set_clipboard_text(text: str) -> bool:
    if not IS_WINDOWS:
        return False
    if not _open_clipboard():
        return False
    handle = None
    try:
        if not _user32.EmptyClipboard():
            return False
        data = text.encode("utf-16-le") + b"\x00\x00"
        handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            return False
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            _kernel32.GlobalFree(handle)
            return False
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            _kernel32.GlobalUnlock(handle)
        if not _user32.SetClipboardData(CF_UNICODETEXT, handle):
            _kernel32.GlobalFree(handle)
            return False
        return True
    finally:
        _user32.CloseClipboard()


def _key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> "_INPUT":
    inp = _INPUT()
    inp.type = 1  # INPUT_KEYBOARD
    inp.u.ki.wVk = vk
    inp.u.ki.wScan = scan
    inp.u.ki.dwFlags = flags
    inp.u.ki.time = 0
    inp.u.ki.dwExtraInfo = 0
    return inp


def _send_inputs(inputs: list) -> bool:
    if not IS_WINDOWS or not inputs:
        return False
    array = (_INPUT * len(inputs))(*inputs)
    sent = _user32.SendInput(len(inputs), array, ctypes.sizeof(_INPUT))
    return int(sent) == len(inputs)


def send_ctrl_v() -> bool:
    """Send Ctrl+V as one input batch."""
    items = [
        _key_input(vk=VK_CONTROL),
        _key_input(vk=VK_V),
        _key_input(vk=VK_V, flags=KEYEVENTF_KEYUP),
        _key_input(vk=VK_CONTROL, flags=KEYEVENTF_KEYUP),
    ]
    return _send_inputs(items)


def send_unicode_text(text: str, char_delay_s: float = 0.0008) -> bool:
    """Type text as Unicode key events. Does not use the clipboard."""
    if not IS_WINDOWS:
        return False
    ok = True
    for ch in text:
        if ch == "\n":
            items = [
                _key_input(vk=VK_RETURN),
                _key_input(vk=VK_RETURN, flags=KEYEVENTF_KEYUP),
            ]
        else:
            units = ch.encode("utf-16-le")
            items = []
            for i in range(0, len(units), 2):
                unit = int.from_bytes(units[i:i + 2], "little")
                items.append(_key_input(scan=unit, flags=KEYEVENTF_UNICODE))
                items.append(_key_input(scan=unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
        if not _send_inputs(items):
            ok = False
            break
        if char_delay_s:
            time.sleep(char_delay_s)
    return ok


def current_foreground_handle() -> int:
    if not IS_WINDOWS:
        try:
            from .desktop_platform import foreground
            return foreground()[2]
        except Exception:
            return 0
    try:
        return int(_user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


class TextInjector:
    """Insert final text into the focused app."""

    def get_clipboard_text(self) -> str | None:
        return get_clipboard_text()

    def current_foreground_handle(self) -> int:
        return current_foreground_handle()

    def set_clipboard_text(self, text: str) -> bool:
        return set_clipboard_text(text)

    def send_paste(self) -> bool:
        return send_ctrl_v()

    def send_unicode(self, text: str) -> bool:
        return send_unicode_text(text)

    def clipboard_has_non_text(self) -> bool:
        return clipboard_has_non_text()

    def insert(
        self,
        text: str,
        context: Context | None = None,
        method: str = "auto",
        restore: bool = True,
        paste_delay_ms: int = 60,
        restore_delay_ms: int = 250,
    ) -> InsertResult:
        if not text:
            return InsertResult(True, "noop", "")
        if context is not None and context.restricted:
            return self._block_with_clipboard(text, "Insertion blocked in a password manager.")
        if not IS_WINDOWS:
            return self._insert_non_windows(text, context, method)
        if context is not None and context.window_handle:
            try:
                current = int(self.current_foreground_handle() or 0)
            except Exception:
                current = 0
            if current and current != context.window_handle:
                return self._block_with_clipboard(
                    text, "Focus moved to another window before insertion."
                )
        if method not in ("auto", "clipboard", "type"):
            method = "auto"
        if method in ("auto", "clipboard"):
            try:
                non_text = bool(self.clipboard_has_non_text())
            except Exception:
                non_text = True
            if non_text:
                if method == "clipboard":
                    return InsertResult(
                        False, "clipboard",
                        "The clipboard holds an image, files or other non-text content, so it was not changed. "
                        "Use the type method or clear the clipboard.",
                    )
                # auto: leave the clipboard alone and type instead
            else:
                result = self._insert_clipboard(text, restore, paste_delay_ms, restore_delay_ms)
                if result.ok or method == "clipboard":
                    return result
                log.warning("Clipboard paste failed: %s", result.message)
        return self._insert_type(text)

    def _insert_non_windows(self, text: str, context: Context | None, method: str) -> InsertResult:
        # Do not replace an unknown clipboard on another platform or type
        # into an unverified window. The transcript remains in History.
        from .desktop_platform import foreground, type_text
        from .context import is_restricted_app
        if method == "clipboard":
            return InsertResult(False, "unsupported", "Automatic clipboard paste is Windows-only. Use Auto or Type, or copy from History.")
        try:
            name, title, handle = foreground()
            if not name or not handle or not context or not context.window_handle or handle != context.window_handle:
                return InsertResult(False, "blocked", "Cannot verify the target window. Copy the transcript from History.")
            if is_restricted_app(name, title):
                return InsertResult(False, "blocked", "Insertion blocked in a password manager. Use History to copy the text.")
            type_text(text)
            return InsertResult(True, "type", "")
        except Exception as exc:
            return InsertResult(False, "type", f"Desktop insertion unavailable: {exc}. Copy from History.")

    def _block_with_clipboard(self, text: str, reason: str) -> InsertResult:
        copied = False
        if IS_WINDOWS:
            try:
                # Never replace an image or files on the clipboard just to leave text there.
                if not self.clipboard_has_non_text():
                    copied = bool(self.set_clipboard_text(text))
            except Exception:
                copied = False
        msg = reason + (" Text copied to clipboard." if copied else " Use History to copy the text.")
        return InsertResult(False, "blocked", msg)

    def _insert_clipboard(self, text: str, restore: bool, paste_delay_ms: int, restore_delay_ms: int) -> InsertResult:
        try:
            saved = self.get_clipboard_text()
        except Exception as exc:
            saved = None
            log.debug("Could not read clipboard: %s", exc)
        if not self.set_clipboard_text(text):
            return InsertResult(False, "clipboard", "Could not write to the clipboard.")
        time.sleep(max(0, paste_delay_ms) / 1000.0)
        pasted = False
        try:
            pasted = bool(self.send_paste())
        except Exception as exc:
            log.warning("Paste failed: %s", exc)
        time.sleep(max(0, restore_delay_ms) / 1000.0)
        if restore and saved is not None and saved != text:
            try:
                self.set_clipboard_text(saved)
            except Exception:
                log.debug("Could not restore the clipboard")
        if not pasted:
            return InsertResult(
                False, "clipboard",
                "Could not send Ctrl+V. The target app may run as administrator, or another app holds the clipboard.",
            )
        return InsertResult(True, "clipboard", "")

    def _insert_type(self, text: str) -> InsertResult:
        try:
            ok = bool(self.send_unicode(text))
        except Exception as exc:
            return InsertResult(False, "type", f"Typing failed: {exc}")
        if not ok:
            return InsertResult(False, "type",
                                "Could not type text. The target app may run as administrator.")
        return InsertResult(True, "type", "")
