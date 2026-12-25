"""Small shared value types."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class SessionState(str, Enum):
    IDLE = "idle"
    RECORDING = "recording"
    COMMITTING = "committing"
    INSERTING = "inserting"


class AsrError(Exception):
    """A speech recognition failure with a stable code."""

    def __init__(self, code: str, message: str = "", retryable: bool = False):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message or code
        self.retryable = retryable


@dataclass
class Transcript:
    text: str
    detected_language: str = ""
    provider: str = ""


@dataclass
class Context:
    app_name: str = ""
    app_type: str = "other"  # email | ai | other
    window_title: str = ""
    restricted: bool = False  # known password manager or secure app
    window_handle: int = 0    # foreground top-level window at session start (0 = unknown)
    before_text: str = ""
    after_text: str = ""
    selected_text: str = ""
    dictionary_context: list[str] = field(default_factory=list)


@dataclass
class InsertResult:
    ok: bool
    method: str = ""
    message: str = ""
