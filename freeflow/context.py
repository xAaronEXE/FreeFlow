"""Active-app context. Read-only and deliberately small.

FreeFlow does not read text from other apps in v1. It only looks at the
foreground window title and process name. That is enough to set the app type
for cleanup, and to block insertion into known password managers.
"""

from __future__ import annotations

import logging
import sys
from typing import Iterable

from .models import Context

log = logging.getLogger(__name__)

# Exact executable names (without .exe). Never match these against window titles:
# a Chrome tab about "housekeeper schedules" is not a password manager.
_RESTRICTED_APPS = frozenset({
    "1password", "1passwordbeta", "bitwarden", "keepass", "keepassx", "keepassxc",
    "lastpass", "dashlane", "enpass", "protonpass", "roboform", "nordpass",
    "keeper", "keeperpasswordmanager", "keepersecurity", "keeperfill", "strongbox",
    "buttercup", "passbolt", "onepassword",
})

_EMAIL_APPS = frozenset({"outlook", "thunderbird", "superhuman", "spark", "mailbird", "em client", "emclient"})
_AI_APPS = frozenset({"chatgpt", "claude", "perplexity", "copilot", "gemini", "ollama"})
_AI_TITLES = ("chatgpt", "claude", "perplexity", "gemini", "copilot")

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL


def _app_stem(app_name: str) -> str:
    name = str(app_name or "").strip().lower().replace("/", "\\").rsplit("\\", 1)[-1]
    return name[:-4] if name.endswith(".exe") else name


def classify_app(app_name: str, window_title: str = "") -> str:
    name = _app_stem(app_name)
    title = (window_title or "").lower()
    if name in _EMAIL_APPS or "gmail" in title or "outlook" in title:
        return "email"
    if name in _AI_APPS or any(k in title for k in _AI_TITLES):
        return "ai"
    return "other"


def is_restricted_app(app_name: str, window_title: str = "") -> bool:
    """True only for known password-manager executables (title is ignored)."""
    return _app_stem(app_name) in _RESTRICTED_APPS


def _foreground_info_windows() -> tuple[str, str]:
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    length = _user32.GetWindowTextLengthW(hwnd)
    title = ""
    if length > 0:
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
    app = ""
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value:
        handle = _kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                size = wintypes.DWORD(1024)
                buf = ctypes.create_unicode_buffer(size.value)
                if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                    exe = buf.value.rsplit("\\", 1)[-1]
                    app = exe[:-4] if exe.lower().endswith(".exe") else exe
            finally:
                _kernel32.CloseHandle(handle)
    return app, title


class ContextCollector:
    def snapshot(self, dictionary_terms: Iterable[str] = ()) -> Context:
        app_name, title = "", ""
        window_handle = 0
        if sys.platform == "win32":
            try:
                app_name, title = _foreground_info_windows()
                window_handle = int(_user32.GetForegroundWindow() or 0)
            except Exception as exc:  # pragma: no cover - defensive
                log.debug("Could not read foreground window: %s", exc)
        else:
            try:
                from .desktop_platform import foreground
                app_name, title, window_handle = foreground()
            except Exception as exc:
                log.debug("Could not read foreground window: %s", exc)
        terms: list[str] = []
        for term in dictionary_terms:
            term = str(term).strip()
            if term and term not in terms:
                terms.append(term)
        return Context(
            app_name=app_name,
            app_type=classify_app(app_name, title),
            window_title=title,
            restricted=is_restricted_app(app_name, title),
            window_handle=window_handle,
            dictionary_context=terms,
        )
