"""Global hotkey handling.

`HotkeyStateMachine` is pure logic. It takes key-down and key-up events and
returns actions. `KeyboardHotkeyListener` feeds it from the OS through the
`keyboard` package on Windows and `pynput` on macOS/X11.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable

log = logging.getLogger(__name__)


class Action(str, Enum):
    START = "start"      # start recording (action.hands_free says if it stays on)
    LOCK = "lock"        # the hands-free combo completed during push-to-talk: keep recording
    COMMIT = "commit"    # stop recording and insert text
    CANCEL = "cancel"    # stop recording and discard audio
    PAUSE = "pause"      # pause or resume hands-free recording


@dataclass(frozen=True)
class HotkeyAction:
    kind: Action
    hands_free: bool = False


_ALIASES = {
    "control": "ctrl",
    "ctrl l": "ctrl", "ctrl r": "ctrl",
    "alt l": "alt", "alt r": "alt",
    "shift l": "shift", "shift r": "shift",
    "cmd l": "win", "cmd r": "win",
    "left ctrl": "ctrl",
    "right ctrl": "ctrl",
    "ctrl_l": "ctrl",
    "ctrl_r": "ctrl",
    "left alt": "alt",
    "right alt": "alt",
    "alt gr": "alt",
    "alt_l": "alt",
    "alt_r": "alt",
    "left shift": "shift",
    "right shift": "shift",
    "shift_l": "shift",
    "shift_r": "shift",
    "windows": "win",
    "left windows": "win",
    "right windows": "win",
    "win": "win",
    "cmd": "win",
    "command": "win",
    "spacebar": "space",
    "escape": "esc",
    "return": "enter",
}

def normalize_key(name: str) -> str:
    key = (name or "").strip().lower().replace("_", " ").strip()
    return _ALIASES.get(key, key)


def parse_combo(text: str) -> frozenset[str]:
    parts = [normalize_key(p) for p in (text or "").split("+") if p.strip()]
    return frozenset(p for p in parts if p)


def format_combo(keys: frozenset[str] | set[str]) -> str:
    order = ["ctrl", "alt", "shift", "win"]
    head = [k for k in order if k in keys]
    tail = sorted(k for k in keys if k not in order)
    return "+".join(head + tail)


class HotkeyStateMachine:
    """Push-to-talk, hands-free toggle and double-tap lock.

    Rules (same contract as the blueprint):
    - Hold push-to-talk, speak, release: commit.
    - Release push-to-talk before short_tap_ms: discard.
    - Double-tap push-to-talk (second press within short_tap_ms): hands-free.
    - Press hands-free hotkey: start hands-free; press again: commit.
    - cancel_key while recording: discard.
    - cancel_key while idle: still emit CANCEL so the app can stop a running
      transcription or insertion (the app ignores it when nothing is running).
    - Any other key within cancel_window_ms of a push-to-talk start: discard.
    """

    def __init__(
        self,
        push_combo: str | frozenset[str],
        hands_free_combo: str | frozenset[str],
        cancel_key: str = "esc",
        short_tap_ms: int = 500,
        cancel_window_ms: int = 1000,
        clock: Callable[[], float] = time.monotonic,
        pause_combo: str | frozenset[str] = "",
    ):
        self.push = frozenset(push_combo) if not isinstance(push_combo, str) else parse_combo(push_combo)
        self.hands_free = (
            frozenset(hands_free_combo)
            if not isinstance(hands_free_combo, str)
            else parse_combo(hands_free_combo)
        )
        self.pause = (
            frozenset(pause_combo)
            if not isinstance(pause_combo, str)
            else parse_combo(pause_combo)
        )
        if not self.push:
            raise ValueError("Push-to-talk hotkey must have at least one key")
        self.cancel_key = normalize_key(cancel_key)
        self.short_tap_ms = short_tap_ms
        self.cancel_window_ms = cancel_window_ms
        self._clock = clock
        self._pressed: set[str] = set()
        self._state = "idle"  # idle | ptt | locked
        self._ptt_started = 0.0
        self._double_tap_until = -1.0

    # -- helpers ---------------------------------------------------------
    def _now_ms(self) -> float:
        return self._clock() * 1000.0

    @property
    def recording(self) -> bool:
        return self._state in ("ptt", "locked")

    def reset(self) -> None:
        """Call when a session ends (text inserted, cancelled or failed)."""
        self._state = "idle"

    def on_session_end(self) -> None:
        self.reset()

    # -- events ----------------------------------------------------------
    def on_key_down(self, raw_key: str) -> HotkeyAction | None:
        key = normalize_key(raw_key)
        first_press = key not in self._pressed
        self._pressed.add(key)
        now = self._now_ms()
        h_down = self.hands_free <= self._pressed
        p_down = self.push <= self._pressed

        if self._state == "idle":
            if key == self.cancel_key and first_press:
                return HotkeyAction(Action.CANCEL)
            if h_down and first_press and key in self.hands_free:
                self._state = "locked"
                self._double_tap_until = -1.0
                return HotkeyAction(Action.START, hands_free=True)
            if p_down and key in self.push:
                locked = now <= self._double_tap_until
                self._double_tap_until = -1.0
                self._ptt_started = now
                self._state = "locked" if locked else "ptt"
                return HotkeyAction(Action.START, hands_free=locked)
            return None

        if self._state == "ptt":
            if key == self.cancel_key:
                self._state = "idle"
                return HotkeyAction(Action.CANCEL)
            if h_down and first_press and key in self.hands_free:
                # The user pressed the full hands-free combo (for example Ctrl+Alt+Space).
                # Push-to-talk started on the shared prefix; keep recording hands-free.
                self._state = "locked"
                return HotkeyAction(Action.LOCK)
            if key not in self.push and now - self._ptt_started <= self.cancel_window_ms:
                # The user pressed another key: this is an app shortcut, not dictation.
                self._state = "idle"
                return HotkeyAction(Action.CANCEL)
            return None

        # locked (hands-free)
        if key == self.cancel_key:
            self._state = "idle"
            return HotkeyAction(Action.CANCEL)
        if self.pause and first_press and key in self.pause and self.pause <= self._pressed:
            return HotkeyAction(Action.PAUSE)
        if h_down and first_press and key in self.hands_free:
            # A fresh press completed the hands-free combo: toggle it off.
            self._state = "idle"
            return HotkeyAction(Action.COMMIT)
        return None

    def on_key_up(self, raw_key: str) -> HotkeyAction | None:
        key = normalize_key(raw_key)
        self._pressed.discard(key)
        now = self._now_ms()
        if self._state != "ptt":
            return None
        if self.push <= self._pressed:
            return None
        # A push-to-talk key was released.
        self._state = "idle"
        held = now - self._ptt_started
        if held < self.short_tap_ms:
            self._double_tap_until = now + self.short_tap_ms
            return HotkeyAction(Action.CANCEL)
        return HotkeyAction(Action.COMMIT)


class KeyboardHotkeyListener:
    """OS keyboard hook adapter.

    `keyboard.hook` runs in its own thread. We never suppress keys, so normal
    typing keeps working. Hooks do not see key presses inside elevated (admin)
    windows unless this app also runs as admin.
    """

    def __init__(self, machine: HotkeyStateMachine, on_action: Callable[[HotkeyAction], None]):
        self.machine = machine
        self.on_action = on_action
        self._hook = None
        self._lock = threading.Lock()
        self._paused = False

    def _callback(self, event) -> None:
        if self._paused:
            return
        try:
            if event.event_type == "down":
                action = self.machine.on_key_down(event.name)
            elif event.event_type == "up":
                action = self.machine.on_key_up(event.name)
            else:
                return
        except Exception:  # pragma: no cover - never kill the hook thread
            log.exception("Hotkey callback failed")
            return
        if action is not None:
            try:
                self.on_action(action)
            except Exception:  # pragma: no cover
                log.exception("Hotkey action handler failed")

    def _pynput_event(self, key, event_type: str) -> None:
        from types import SimpleNamespace
        name = getattr(key, "char", None) or getattr(key, "name", "") or ""
        if len(name) == 1 and 1 <= ord(name) <= 26:
            name = chr(ord(name) + 96)
        if name:
            self._callback(SimpleNamespace(name=name, event_type=event_type))

    def start(self) -> None:

        with self._lock:
            if self._hook is not None:
                return
            self._paused = False
            if sys.platform == "win32":
                import keyboard
                self._hook = keyboard.hook(self._callback, suppress=False)
            else:
                from .desktop_platform import require_input_access
                require_input_access()
                from pynput.keyboard import Listener
                hook = Listener(on_press=lambda key: self._pynput_event(key, "down"),
                                on_release=lambda key: self._pynput_event(key, "up"),
                                suppress=False)
                hook.start()
                hook.wait()
                self._hook = hook

    def stop(self) -> None:

        with self._lock:
            if self._hook is None:
                return
            try:
                if sys.platform == "win32":
                    import keyboard
                    keyboard.unhook(self._hook)
                else:
                    self._hook.stop()
            except Exception:  # pragma: no cover
                log.exception("Failed to remove keyboard hook")
            self._hook = None

    def pause(self) -> None:
        """Ignore keys while the user edits hotkeys or types in our own window."""
        self._paused = True
        self.machine.reset()

    def resume(self) -> None:
        self.machine._pressed.clear()
        self.machine.reset()
        self._paused = False
