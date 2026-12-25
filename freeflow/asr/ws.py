"""WebSocket speech-to-text client for the FreeFlow wire contract v1.

Protocol (JSON text frames, one socket per dictation):
  client -> auth {access_token, language?, context?}
  server -> {"status":"auth"}
  client -> append {position, audio_packets:{packets, volumes, packet_duration,
                    audio_encoding:"wav", byte_encoding:"base64"}}
  server -> text {position, final:false|true, body:{text, detected_language}}
  client -> commit {total_packets}
  server -> error {code, message, retryable}

Packets are complete WAV files: 44-byte header + 32000 bytes of 16 kHz mono
16-bit PCM (1.0 s), or a zero-padded final packet of the same size.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import queue
import threading
import time
from typing import Any, Callable

import numpy as np

from ..audio import CHUNK_SAMPLES, wav_packet
from ..models import AsrError, Context, Transcript
from .base import AsrProvider

log = logging.getLogger(__name__)

PACKET_WAV_BYTES = 44 + CHUNK_SAMPLES * 2  # 32044 bytes for 1.0 s
MAX_PACKETS_PER_APPEND = 10


def build_auth_message(token: str, language: str, context: Context | None) -> dict[str, Any]:
    msg: dict[str, Any] = {"type": "auth", "access_token": token}
    lang = (language or "").strip()
    if lang:
        msg["language"] = [lang]
    if context is not None:
        ctx: dict[str, Any] = {}
        if context.app_name:
            app_type = context.app_type if context.app_type in ("email", "ai", "other") else "other"
            ctx["app"] = {"name": context.app_name[:100], "type": app_type}
        if context.dictionary_context:
            seen: list[str] = []
            for term in context.dictionary_context:
                term = str(term).strip()[:60]
                if term and term not in seen:
                    seen.append(term)
                if len(seen) >= 1000:
                    break
            if seen:
                ctx["dictionary_context"] = seen
        if context.before_text or context.after_text or context.selected_text:
            ctx["textbox_contents"] = {
                "before_text": context.before_text[:200],
                "selected_text": context.selected_text[:2000],
                "after_text": context.after_text[:100],
            }
        if ctx:
            msg["context"] = ctx
    return msg


def _pad_packet(samples: np.ndarray) -> bytes:
    """Encode float32 samples into one full 1.0 s WAV packet, padded with silence."""
    x = np.asarray(samples, dtype=np.float32).reshape(-1)
    if x.size < CHUNK_SAMPLES:
        x = np.concatenate([x, np.zeros(CHUNK_SAMPLES - x.size, dtype=np.float32)])
    elif x.size > CHUNK_SAMPLES:
        x = x[:CHUNK_SAMPLES]
    data = wav_packet(x)
    if len(data) != PACKET_WAV_BYTES:  # pragma: no cover - guard against format drift
        raise AsrError("INVALID_AUDIO_FORMAT", f"packet size {len(data)} != {PACKET_WAV_BYTES}")
    return data


class WebSocketAsr(AsrProvider):
    name = "websocket"
    per_session_close = True

    def __init__(
        self,
        url: str,
        token: str = "",
        language: str = "en",
        connect_timeout_ms: int = 1500,
        auth_timeout_ms: int = 1000,
        commit_timeout_ms: int = 2000,
        packet_duration: float = 1.0,
    ):
        self.url = (url or "").strip()
        self.token = token or ""
        self.language = language or ""
        self.connect_timeout = connect_timeout_ms / 1000.0
        self.auth_timeout = auth_timeout_ms / 1000.0
        self.commit_timeout = commit_timeout_ms / 1000.0
        self.packet_duration = float(packet_duration)
        self.last_timings: dict[str, float] = {}

        self._lock = threading.Lock()
        self._out: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ws = None
        self._context: Context | None = None
        self._on_partial: Callable[[str], None] | None = None
        self._final_event = threading.Event()
        self._final_text: str | None = None
        self._detected_language = ""
        self._error: AsrError | None = None
        self._cancelled = False
        self._session_id = 0
        self._sent_packets = 0
        self._started_at = 0.0

    # -- provider API -----------------------------------------------------
    def start(
        self,
        context: Context,
        on_partial: Callable[[str], None] | None = None,
        audio_source: Callable[[], np.ndarray] | None = None,
    ) -> None:
        self.cancel()  # close any previous session
        if not self.url:
            raise AsrError("CONFIG_ERROR", "WebSocket ASR URL is not set")
        with self._lock:
            self._session_id += 1
            self._out = queue.Queue()
            self._context = context
            self._on_partial = on_partial
            self._final_event = threading.Event()
            self._final_text = None
            self._detected_language = ""
            self._error = None
            self._cancelled = False
            self._sent_packets = 0
            self._started_at = time.perf_counter()
            thread = threading.Thread(
                target=self._run,
                args=(self._session_id,),
                name="freeflow-ws",
                daemon=True,
            )
            self._thread = thread
            thread.start()

    def send_chunk(self, position: int, wav_bytes: bytes, volume: float, duration: float) -> None:
        with self._lock:
            if self._cancelled:
                return
            self._out.put(("packet", bytes(wav_bytes), float(volume)))

    def finish(self, audio: np.ndarray, chunks_sent: int = 0) -> Transcript:
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        with self._lock:
            if self._cancelled:
                return Transcript("")
        if audio.size == 0:
            self.cancel()
            return Transcript("")
        # Complete seconds were already sent as 1 s chunks by send_chunk().
        # A partial final second is padded with silence so all packets stay 1.0 s.
        full_packets = int(math.ceil(audio.size / float(CHUNK_SAMPLES)))
        remainder = audio.size - (full_packets - 1) * CHUNK_SAMPLES
        if remainder < CHUNK_SAMPLES:
            tail = audio[(full_packets - 1) * CHUNK_SAMPLES:]
            volume = float(np.sqrt(np.mean(np.square(tail), dtype=np.float64))) if tail.size else 0.0
            self._out.put(("packet", _pad_packet(tail), max(0.0, min(1.0, volume))))
        self._out.put(("finish", full_packets))
        if not self._final_event.wait(self.commit_timeout + 0.75):
            self._fail(AsrError("FINAL_TIMEOUT", "No final transcript before the timeout", retryable=True))
        with self._lock:
            error = self._error
            text = self._final_text
            detected = self._detected_language
            cancelled = self._cancelled
        self._join_worker()
        if cancelled:
            return Transcript("")
        if error is not None:
            raise error
        if text is None:
            raise AsrError("FINAL_TIMEOUT", "No final transcript before the timeout", retryable=True)
        return Transcript(text, detected or self.language, "websocket")

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            ws = self._ws
            session = self._session_id
            thread = self._thread
        if ws is not None and thread is not None and thread.is_alive():
            try:
                ws.close(code=1000, reason="client_cancel")
            except Exception:
                pass
        self._out.put(("wake",))
        self._final_event.set()
        self._join_worker()

    def close(self) -> None:
        self.cancel()

    # -- worker -----------------------------------------------------------
    def _join_worker(self) -> None:
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.5)
        self._thread = None

    def _set_error(self, session: int, error: AsrError) -> None:
        with self._lock:
            if session != self._session_id or self._cancelled:
                return
            if self._error is None:
                self._error = error
        self._final_event.set()

    def _fail(self, error: AsrError) -> None:
        with self._lock:
            if self._error is None:
                self._error = error
        self._final_event.set()

    def _is_cancelled(self, session: int) -> bool:
        with self._lock:
            return self._cancelled or session != self._session_id

    def _run(self, session: int) -> None:
        try:
            from websockets.sync.client import connect
            from websockets.exceptions import ConnectionClosed, InvalidURI, WebSocketException
        except Exception as exc:  # pragma: no cover
            self._set_error(session, AsrError("ASR_UNAVAILABLE", f"websockets is missing: {exc}"))
            return

        ws = None
        try:
            t_connect = time.perf_counter()
            try:
                ws = connect(
                    self.url,
                    open_timeout=self.connect_timeout,
                    close_timeout=1.0,
                    ping_interval=20.0,
                    ping_timeout=5.0,
                    max_size=4 * 1024 * 1024,
                    proxy=None,
                )
            except (TimeoutError, OSError, InvalidURI, WebSocketException) as exc:
                self._set_error(session, AsrError("CONNECTION_FAILED", f"Could not connect: {exc}", retryable=True))
                return
            with self._lock:
                if session != self._session_id or self._cancelled:
                    try:
                        ws.close(code=1000, reason="client_cancel")
                    except Exception:
                        pass
                    return
                self._ws = ws
            with self._lock:
                context = self._context
            auth_msg = build_auth_message(self.token, self.language, context)
            raw = json.dumps(auth_msg, ensure_ascii=False)
            if len(raw.encode("utf-8")) > 32 * 1024:
                raise AsrError("CONTEXT_TOO_LARGE", "Context is larger than 32 KB; trim dictionary or text")
            ws.send(raw)
            self.last_timings["connect_s"] = time.perf_counter() - t_connect

            # Wait for auth acknowledgement.
            deadline = time.monotonic() + self.auth_timeout
            while True:
                if self._is_cancelled(session):
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AsrError("AUTH_TIMEOUT", "No auth acknowledgement before the timeout", retryable=True)
                try:
                    incoming = ws.recv(timeout=min(0.05, remaining))
                except TimeoutError:
                    continue
                message = self._parse(incoming)
                status = message.get("status")
                if status == "auth":
                    break
                if status == "error":
                    raise AsrError(
                        str(message.get("code") or "SERVER_ERROR"),
                        str(message.get("message") or ""),
                        bool(message.get("retryable", False)),
                    )
                raise AsrError("INVALID_MESSAGE", f"Expected auth acknowledgement, got: {status!r}")

            # Stream audio, then commit, then wait for the final transcript.
            commit_deadline: float | None = None
            committed = False
            pending: list[tuple[bytes, float]] = []

            def flush_batch() -> None:
                nonlocal pending
                while pending:
                    batch, pending = pending[:MAX_PACKETS_PER_APPEND], pending[MAX_PACKETS_PER_APPEND:]
                    with self._lock:
                        position = self._sent_packets
                        self._sent_packets += len(batch)
                    msg = {
                        "type": "append",
                        "position": position,
                        "audio_packets": {
                            "packets": [base64.b64encode(p[0]).decode("ascii") for p in batch],
                            "volumes": [p[1] for p in batch],
                            "packet_duration": self.packet_duration,
                            "audio_encoding": "wav",
                            "byte_encoding": "base64",
                        },
                    }
                    ws.send(json.dumps(msg))

            while True:
                if self._is_cancelled(session):
                    return
                # Send queued audio.
                wake = False
                try:
                    while True:
                        item = self._out.get_nowait()
                        kind = item[0]
                        if kind == "packet":
                            pending.append((item[1], item[2]))
                            if len(pending) >= MAX_PACKETS_PER_APPEND and not committed:
                                flush_batch()
                        elif kind == "finish":
                            flush_batch()
                            total = int(item[1])
                            with self._lock:
                                sent = self._sent_packets
                            if total != sent:
                                raise AsrError("CLIENT_PROTOCOL_ERROR",
                                               f"local packet count mismatch: audio needs {total}, queued {sent}")
                            ws.send(json.dumps({"type": "commit", "total_packets": total}))
                            committed = True
                            commit_deadline = time.monotonic() + self.commit_timeout
                            self.last_timings["commit_at"] = time.perf_counter()
                        elif kind == "wake":
                            wake = True
                            break
                except queue.Empty:
                    pass
                if pending and not committed:
                    # Send whatever is queued right away so partial results stay live.
                    flush_batch()
                if wake:
                    return
                # Receive with a short poll so sends are not delayed.
                if committed:
                    remaining = commit_deadline - time.monotonic() if commit_deadline else 0.0
                    if remaining <= 0:
                        raise AsrError("FINAL_TIMEOUT", "No final transcript before the timeout", retryable=True)
                    poll = min(0.02, remaining)
                else:
                    poll = 0.02
                try:
                    incoming = ws.recv(timeout=poll)
                except TimeoutError:
                    continue
                message = self._parse(incoming)
                status = message.get("status")
                if status == "text":
                    body = message.get("body")
                    if not isinstance(body, dict) or not isinstance(body.get("text"), str):
                        raise AsrError("INVALID_MESSAGE", "text message without body.text")
                    text = body["text"]
                    is_final = bool(message.get("final", False))
                    if is_final:
                        with self._lock:
                            self._final_text = text
                            self._detected_language = str(body.get("detected_language") or "")
                        self.last_timings["final_ms"] = (time.perf_counter() - self._started_at) * 1000.0
                        self._final_event.set()
                        return
                    callback = self._on_partial
                    if callback is not None and not self._is_cancelled(session):
                        try:
                            callback(text)
                        except Exception:
                            log.exception("Partial callback failed")
                elif status == "error":
                    raise AsrError(
                        str(message.get("code") or "SERVER_ERROR"),
                        str(message.get("message") or ""),
                        bool(message.get("retryable", False)),
                    )
                elif status == "info":
                    continue
                else:
                    raise AsrError("INVALID_MESSAGE", f"Unknown message status: {status!r}")

        except AsrError as exc:
            if not self._is_cancelled(session):
                self._set_error(session, exc)
        except (ConnectionClosed, WebSocketException, OSError) as exc:
            if not self._is_cancelled(session):
                code = None
                try:
                    code = exc.rcvd.code if getattr(exc, "rcvd", None) is not None else None
                except Exception:
                    code = None
                mapped = {
                    4001: ("AUTH_INVALID", "The server rejected the token", False),
                    4002: ("PROTOCOL_ERROR", "The server closed the connection for a protocol error", False),
                    4003: ("AUDIO_TOO_LARGE", "The recording is too long or too large", False),
                }.get(code)
                if mapped:
                    error = AsrError(mapped[0], mapped[1], mapped[2])
                else:
                    error = AsrError("CONNECTION_CLOSED", f"Connection closed before the final text: {exc}",
                                     retryable=True)
                self._set_error(session, error)
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("WebSocket worker crashed")
            self._set_error(session, AsrError("CLIENT_ERROR", str(exc)))
        finally:
            with self._lock:
                if self._ws is ws:
                    self._ws = None
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass

    @staticmethod
    def _parse(raw: Any) -> dict[str, Any]:
        try:
            message = json.loads(raw)
        except Exception as exc:
            raise AsrError("INVALID_MESSAGE", f"Server sent invalid JSON: {exc}") from exc
        if not isinstance(message, dict):
            raise AsrError("INVALID_MESSAGE", "Server message is not an object")
        return message
