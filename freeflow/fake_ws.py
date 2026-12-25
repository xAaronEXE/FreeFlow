"""A small in-process WebSocket ASR server that follows the wire contract.

Used by the tests and by `python -m freeflow fake-server` for manual testing of
WebSocket mode. It does no real speech recognition; it returns canned text.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

PACKET_BYTES = 44 + 32000


def valid_wav_packet(audio: bytes) -> bool:
    """Check the fixed 16 kHz mono 16-bit PCM WAV packet layout."""
    if len(audio) != PACKET_BYTES:
        return False
    try:
        return (
            audio[0:4] == b"RIFF" and audio[8:12] == b"WAVE"
            and audio[12:16] == b"fmt " and audio[36:40] == b"data"
            and int.from_bytes(audio[16:20], "little") == 16
            and int.from_bytes(audio[20:22], "little") == 1      # PCM
            and int.from_bytes(audio[22:24], "little") == 1      # mono
            and int.from_bytes(audio[24:28], "little") == 16000  # sample rate
            and int.from_bytes(audio[34:36], "little") == 16      # bits per sample
            and int.from_bytes(audio[40:44], "little") == 32000   # data bytes
        )
    except Exception:
        return False


class FakeAsrServer:
    def __init__(
        self,
        mode: str = "normal",
        token: str = "test-token",
        final_text: str = "This is a test of FreeFlow WebSocket mode.",
        partial_text: str = "This is a test",
        port: int = 0,
        commit_delay_s: float = 0.0,
    ):
        self.mode = mode
        self.token = token
        self.final_text = final_text
        self.partial_text = partial_text
        self.port = port
        self.commit_delay_s = commit_delay_s

        self._server = None
        self._thread: threading.Thread | None = None
        self.started = threading.Event()
        self.packets: list[int] = []
        self.volumes: list[float] = []
        self.appends: list[int] = []
        self.append_counts: list[int] = []
        self.commit_total: int | None = None
        self.auth_messages: list[dict[str, Any]] = []
        self.protocol_errors: list[str] = []

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}/v1/dictation"

    def start(self) -> "FakeAsrServer":
        from websockets.sync.server import serve

        self._server = serve(self._handler, "127.0.0.1", self.port, ping_interval=None, max_size=4 * 1024 * 1024)
        self.port = self._server.socket.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, name="fake-asr", daemon=True)
        self._thread.start()
        self.started.set()
        return self

    def _serve(self) -> None:
        try:
            self._server.serve_forever()
        except Exception:
            pass

    def stop(self) -> None:
        server = self._server
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
        self._server = None

    # -- protocol ---------------------------------------------------------
    def _send(self, ws, payload: dict[str, Any]) -> None:
        ws.send(json.dumps(payload))

    def _error(self, ws, code: str, message: str, retryable: bool = False, close: bool = True) -> None:
        self._send(ws, {"status": "error", "code": code, "message": message, "retryable": retryable})
        if close:
            ws.close(code=4002, reason=code)

    def _handler(self, ws) -> None:
        try:
            self._session(ws)
        except Exception as exc:  # connection closed by the client is normal
            self.protocol_errors.append(f"handler: {type(exc).__name__}: {exc}")

    def _session(self, ws) -> None:
        # -- auth
        try:
            raw = ws.recv(timeout=3.0)
        except TimeoutError:
            self._error(ws, "AUTH_TIMEOUT", "No auth message")
            return
        try:
            message = json.loads(raw)
        except Exception:
            self._error(ws, "INVALID_MESSAGE", "Auth is not valid JSON")
            return
        if not isinstance(message, dict) or message.get("type") != "auth":
            self._error(ws, "INVALID_MESSAGE", "First message must be auth")
            return
        self.auth_messages.append(message)
        if self.mode == "auth_close":
            ws.close(code=4001, reason="auth failed")
            return
        if self.mode == "auth_error" or message.get("access_token") != self.token:
            self._error(ws, "AUTH_INVALID", "Token rejected")
            return
        self._send(ws, {"status": "auth"})
        if self.mode == "silent_auth":
            time.sleep(5.0)
            return
        if self.mode == "auth_error_retryable":
            self._error(ws, "OVERLOADED", "Try again", retryable=True)
            return

        expected_position = 0
        duration: float | None = None
        total_packets = 0
        partial_sent = False
        while True:
            try:
                raw = ws.recv(timeout=10.0)
            except TimeoutError:
                self._error(ws, "IDLE_TIMEOUT", "No message for 10 s", retryable=True)
                return
            try:
                message = json.loads(raw)
            except Exception:
                self._error(ws, "INVALID_MESSAGE", "Not valid JSON")
                return
            if not isinstance(message, dict):
                self._error(ws, "INVALID_MESSAGE", "Message must be an object")
                return
            kind = message.get("type")
            if kind == "append":
                if (self.mode == "error_on_append"):
                    self._error(ws, "INTERNAL_ERROR", "Boom", retryable=True)
                    return
                position = message.get("position")
                packets_obj = message.get("audio_packets")
                if not isinstance(packets_obj, dict):
                    self._error(ws, "INVALID_MESSAGE", "Missing audio_packets")
                    return
                packets = packets_obj.get("packets")
                volumes = packets_obj.get("volumes")
                p_dur = packets_obj.get("packet_duration")
                if not isinstance(packets, list) or not packets or not isinstance(volumes, list):
                    self._error(ws, "INVALID_MESSAGE", "packets/volumes must be lists")
                    return
                if len(packets) != len(volumes):
                    self._error(ws, "VOLUME_COUNT_MISMATCH", "volumes length must match packets")
                    return
                if packets_obj.get("audio_encoding") != "wav":
                    self._error(ws, "INVALID_AUDIO_FORMAT", "audio_encoding must be wav")
                    return
                if packets_obj.get("byte_encoding") != "base64":
                    self._error(ws, "UNSUPPORTED_ENCODING", "byte_encoding must be base64")
                    return
                if not isinstance(p_dur, (int, float)) or p_dur <= 0:
                    self._error(ws, "INVALID_MESSAGE", "packet_duration must be positive")
                    return
                if duration is None:
                    duration = float(p_dur)
                elif abs(float(p_dur) - duration) > 0.001:
                    self._error(ws, "CHUNK_DURATION_MISMATCH", "packet_duration changed")
                    return
                if position != expected_position:
                    self._error(ws, "POSITION_MISMATCH", f"Expected position {expected_position}, got {position}")
                    return
                for b64, vol in zip(packets, volumes):
                    if not isinstance(b64, str) or not (0.0 <= float(vol) <= 1.0):
                        self._error(ws, "INVALID_MESSAGE", "Bad packet or volume")
                        return
                    try:
                        audio = base64.b64decode(b64, validate=True)
                    except Exception:
                        self._error(ws, "INVALID_MESSAGE", "Packet is not valid base64")
                        return
                    if not valid_wav_packet(audio):
                        self._error(ws, "INVALID_AUDIO_FORMAT",
                                    f"Expected a 16 kHz mono 16-bit PCM WAV packet of {PACKET_BYTES} bytes")
                        return
                    self.packets.append(len(audio))
                    self.volumes.append(float(vol))
                self.appends.append(position)
                self.append_counts.append(len(packets))
                expected_position += len(packets)
                total_packets += len(packets)
                if not partial_sent and self.mode != "no_partials":
                    partial_sent = True
                    self._send(ws, {
                        "status": "text", "position": total_packets, "final": False,
                        "body": {"text": self.partial_text, "detected_language": "en"},
                    })
            elif kind == "commit":
                total = message.get("total_packets")
                self.commit_total = total
                if total != expected_position:
                    self._error(ws, "COMMIT_COUNT_MISMATCH",
                                f"Expected {expected_position} packets, got {total}")
                    return
                if total == 0:
                    self._error(ws, "EMPTY_SESSION", "No audio was sent")
                    return
                if self.mode == "silent":
                    time.sleep(5.0)
                    return
                if self.mode == "error_on_commit":
                    self._error(ws, "MODEL_TIMEOUT", "Speech model timed out", retryable=True)
                    return
                if self.mode == "close_on_commit":
                    ws.close(code=1011, reason="server crashed")
                    return
                if self.commit_delay_s:
                    time.sleep(self.commit_delay_s)
                text = self.final_text
                if self.mode == "echo":
                    text = f"Received {total} packets."
                self._send(ws, {
                    "status": "text", "position": total, "final": True,
                    "body": {"text": text, "detected_language": "en"},
                })
                ws.close(code=1000, reason="done")
                return
            else:
                self._error(ws, "INVALID_MESSAGE", f"Unknown message type: {kind!r}")
                return
