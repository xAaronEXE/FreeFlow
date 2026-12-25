"""Provider interface shared by local and WebSocket speech recognition."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

import numpy as np

from ..models import Context, Transcript


class AsrProvider(ABC):
    name: str = "base"
    # True when the provider owns a per-session resource (for example a WebSocket)
    # that the engine may close after a session. Shared local models keep False.
    per_session_close: bool = False

    @abstractmethod
    def start(
        self,
        context: Context,
        on_partial: Callable[[str], None] | None = None,
        audio_source: Callable[[], np.ndarray] | None = None,
    ) -> None:
        """Begin a new dictation session. Must return quickly."""

    def send_chunk(self, position: int, wav_bytes: bytes, volume: float, duration: float) -> None:
        """One complete 1.0 s WAV packet, in order. Local providers ignore this."""

    @abstractmethod
    def finish(self, audio: np.ndarray, chunks_sent: int = 0) -> Transcript:
        """End the session and return the final transcript. May block."""

    @abstractmethod
    def cancel(self) -> None:
        """Drop the session. Must never insert text afterwards."""

    def close(self) -> None:
        self.cancel()
