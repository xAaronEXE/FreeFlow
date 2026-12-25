"""Dictation session controller.

Owns the state machine and ties together context, capture, speech recognition,
cleanup, insertion and history. UI code listens to events. All blocking work
runs on worker threads so the hotkey callback returns at once.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from .audio import AudioCapture
from .config import Config
from .models import AsrError, Context, SessionState, Transcript
from .cleanup import TextCleaner

log = logging.getLogger(__name__)


@dataclass
class _Session:
    id: int
    cfg: Config
    hands_free: bool
    context: Context
    provider: Any = None
    capture: Any = None
    chunks_sent: int = 0
    started_at: float = 0.0
    release_at: float = 0.0
    audio: Any = None
    clean_ms: int = 0


class DictationEngine:
    def __init__(
        self,
        get_config: Callable[[], Config],
        asr_factory: Callable[[Config], Any],
        cleaner: TextCleaner,
        injector: Any,
        context_provider: Any,
        history: Any = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        capture_factory: Callable[..., Any] = AudioCapture,
    ):
        self._get_config = get_config
        self._asr_factory = asr_factory
        self._cleaner = cleaner
        self._injector = injector
        self._context_provider = context_provider
        self._history = history
        self._on_event = on_event
        self._capture_factory = capture_factory

        self._lock = threading.RLock()
        self._state = SessionState.IDLE
        self._session: _Session | None = None
        self._cancel_token = threading.Event()
        self._next_id = 0
        self._final_thread: threading.Thread | None = None

    # -- properties -------------------------------------------------------
    @property
    def state(self) -> SessionState:
        with self._lock:
            return self._state

    def emit(self, kind: str, payload: dict[str, Any] | None = None) -> None:
        callback = self._on_event
        if callback is None:
            return
        try:
            callback(kind, payload or {})
        except Exception:
            log.exception("Event callback failed")

    # -- session control --------------------------------------------------
    def start(self, hands_free: bool = False) -> bool:
        with self._lock:
            if self._state != SessionState.IDLE:
                return False
            cfg = self._get_config().copy()
            cfg.normalize()
            self._next_id += 1
            sid = self._next_id
            self._cancel_token = threading.Event()
            token = self._cancel_token
            try:
                context = self._build_context(cfg)
            except Exception:
                log.exception("Context snapshot failed")
                context = Context()
            session = _Session(id=sid, cfg=cfg, hands_free=hands_free, context=context,
                               started_at=time.perf_counter())
            self._session = session
            self._state = SessionState.RECORDING

        try:
            provider = self._asr_factory(cfg)
            session.provider = provider
        except Exception as exc:
            self._emit_error_and_finish(session, "ASR_UNAVAILABLE", f"Speech recognition is not available: {exc}",
                                        retryable=False, stage="setup")
            return False

        def on_level(level: float) -> None:
            if token.is_set():
                return
            self.emit("level", {"session": sid, "value": max(0.0, min(1.0, float(level)))})

        def on_chunk(position: int, wav_bytes: bytes, volume: float, duration: float) -> None:
            if token.is_set():
                return
            try:
                session.provider.send_chunk(position, wav_bytes, volume, duration)
                session.chunks_sent = max(session.chunks_sent, position + 1)
            except Exception:
                log.exception("send_chunk failed")

        def on_max_duration() -> None:
            if token.is_set():
                return
            threading.Thread(target=self.commit, name="freeflow-maxlen", daemon=True).start()

        def on_partial(text: str) -> None:
            if token.is_set():
                return
            with self._lock:
                if self._session is not session or self._state not in (SessionState.RECORDING, SessionState.COMMITTING):
                    return
            self.emit("partial", {"session": sid, "text": text})

        try:
            capture = self._capture_factory(
                device=cfg.input_device,
                max_seconds=cfg.max_record_seconds,
                on_level=on_level,
                on_chunk=on_chunk,
                on_max_duration=on_max_duration,
            )
            session.capture = capture
        except Exception as exc:
            log.exception("Could not create capture")
            try:
                provider.cancel()
            except Exception:
                pass
            code = getattr(exc, "code", None) or "MIC_ERROR"
            self._emit_error_and_finish(session, code, str(exc), retryable=True, stage="capture")
            return False

        try:
            provider.start(context, on_partial=on_partial, audio_source=capture.snapshot)
        except Exception as exc:
            log.exception("Speech provider failed to start")
            try:
                provider.cancel()
            except Exception:
                pass
            try:
                capture.close()
            except Exception:
                pass
            code = getattr(exc, "code", None) or "ASR_UNAVAILABLE"
            message = getattr(exc, "message", None) or str(exc)
            self._emit_error_and_finish(session, code, message, retryable=True, stage="asr")
            return False

        try:
            capture.start()
        except Exception as exc:
            log.exception("Could not start capture")
            try:
                provider.cancel()
            except Exception:
                pass
            try:
                capture.close()
            except Exception:
                pass
            code = getattr(exc, "code", None) or "MIC_ERROR"
            self._emit_error_and_finish(session, code, str(exc), retryable=True, stage="capture")
            return False

        self.emit("state", {"state": SessionState.RECORDING.value, "session": sid, "hands_free": hands_free})
        self.emit("context", {"session": sid, "app": context.app_name, "app_type": context.app_type})
        log.info("Session %s started (hands_free=%s, app=%s)", sid, hands_free, context.app_name or "?")
        return True

    def commit(self) -> bool:
        with self._lock:
            session = self._session
            if self._state != SessionState.RECORDING or session is None:
                return False
            self._state = SessionState.COMMITTING
            session.release_at = time.perf_counter()
        self.emit("state", {"state": SessionState.COMMITTING.value, "session": session.id})
        audio = np.zeros(0, dtype=np.float32)
        capture = session.capture
        if capture is not None:
            try:
                audio = capture.stop()
            except Exception:
                log.exception("Stopping capture failed")
        session.audio = audio
        self.emit("level", {"session": session.id, "value": 0.0})
        thread = threading.Thread(
            target=self._finalize, args=(session, self._cancel_token), name="freeflow-finalize", daemon=True
        )
        self._final_thread = thread
        thread.start()
        return True

    def cancel(self) -> bool:
        with self._lock:
            session = self._session
            if self._state == SessionState.IDLE or session is None:
                return False
            self._cancel_token.set()
            self._state = SessionState.IDLE
            self._session = None
        capture = session.capture
        provider = session.provider
        if capture is not None:
            try:
                capture.close()
            except Exception:
                pass
        if provider is not None:
            try:
                provider.cancel()
            except Exception:
                log.exception("Provider cancel failed")
        self.emit("state", {"state": SessionState.IDLE.value, "session": session.id, "cancelled": True})
        log.info("Session %s cancelled", session.id)
        return True

    def mark_hands_free(self) -> None:
        """The hands-free combo completed during push-to-talk; keep this session."""
        with self._lock:
            if self._session is not None and self._state == SessionState.RECORDING:
                self._session.hands_free = True

    def shutdown(self) -> None:
        try:
            self.cancel()
        except Exception:
            pass
        thread = self._final_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def wait_idle(self, timeout: float = 10.0) -> bool:
        """Test helper: wait for the current finalize worker to finish."""
        thread = self._final_thread
        if thread is not None:
            thread.join(timeout=timeout)
        return self.state == SessionState.IDLE

    # -- worker -----------------------------------------------------------
    def _finalize(self, session: _Session, token: threading.Event) -> None:
        sid = session.id
        cfg = session.cfg
        try:
            try:
                transcript: Transcript = session.provider.finish(session.audio, session.chunks_sent)
            except AsrError as exc:
                if not token.is_set():
                    self._emit_error_and_finish(session, exc.code, exc.message, exc.retryable, stage="asr")
                return
            except Exception as exc:
                log.exception("Speech recognition crashed")
                if not token.is_set():
                    self._emit_error_and_finish(session, "ASR_FAILED", str(exc), retryable=True, stage="asr")
                return
            if token.is_set() or not self._is_current(session):
                return
            raw = (transcript.text or "").strip()
            if not raw:
                self._emit_error_and_finish(session, "NO_SPEECH", "No speech detected.", retryable=False, stage="asr")
                return
            self.emit("transcript", {"session": sid, "raw": raw, "provider": transcript.provider})

            text = raw
            if cfg.cleanup_enabled:
                t_clean = time.perf_counter()
                try:
                    cleaned = self._cleaner.clean(raw, cfg, session.context)
                except Exception:
                    log.exception("Cleanup crashed; inserting raw text")
                    cleaned = raw
                session.clean_ms = int((time.perf_counter() - t_clean) * 1000)
                if not (cleaned or "").strip():
                    # The recognizer heard only fillers ("um, uh") or nothing usable.
                    self._emit_error_and_finish(session, "NO_SPEECH", "No speech detected.",
                                                retryable=False, stage="cleanup")
                    return
                text = cleaned.strip()
            text = (text or "").strip()
            if not text:
                self._emit_error_and_finish(session, "NO_SPEECH", "No speech detected.", retryable=False, stage="asr")
                return
            if token.is_set() or not self._is_current(session):
                return

            # The user may click another text box (or another window) while
            # speaking. Read the focused window again right before insertion so
            # the text lands in the text box that has focus when dictation ends.
            start_app = (session.context.app_name if session.context else "") or "?"
            target_context = self._refresh_context(session)
            if target_context is not None:
                session.context = target_context
                target_app = target_context.app_name or "?"
                if target_app != start_app:
                    log.info("Session %s target changed: %s -> %s", sid, start_app, target_app)

            with self._lock:
                if self._session is not session or token.is_set():
                    return
                self._state = SessionState.INSERTING
            self.emit("state", {"session": sid, "state": SessionState.INSERTING.value, "text": text})
            try:
                result = self._injector.insert(
                    text,
                    session.context,
                    method=cfg.insert_method,
                    restore=cfg.restore_clipboard,
                    paste_delay_ms=cfg.paste_delay_ms,
                    restore_delay_ms=cfg.restore_delay_ms,
                )
            except Exception as exc:
                log.exception("Text insertion crashed")
                from .models import InsertResult

                result = InsertResult(False, "error", f"Text insertion failed: {exc}")
            if token.is_set() or not self._is_current(session):
                return
            latency_ms = int((time.perf_counter() - session.release_at) * 1000) if session.release_at else 0
            if result.ok:
                self.emit("result", {
                    "session": sid, "ok": True, "text": text, "raw": raw,
                    "method": result.method, "latency_ms": latency_ms,
                })
            else:
                self.emit("result", {
                    "session": sid, "ok": False, "text": text, "raw": raw,
                    "method": result.method, "message": result.message, "latency_ms": latency_ms,
                })
            self._remember(session, text, raw, latency_ms, result.ok)
            log.info("Session %s done: ok=%s method=%s latency=%d ms clean=%d ms chars=%d",
                     sid, result.ok, result.method, latency_ms, getattr(session, "clean_ms", 0), len(text))
        finally:
            self._finish_if_current(session)

    # -- helpers ----------------------------------------------------------
    def _build_context(self, cfg: Config) -> Context:
        # Only the correct spellings go to the recognizer. Wrong forms (keys) stay
        # in the cleanup step so they do not bias what the model hears.
        terms: list[str] = []
        for value in cfg.dictionary.values():
            term = str(value).strip()
            if term and term not in terms:
                terms.append(term)
        return self._context_provider.snapshot(terms)

    def _refresh_context(self, session: _Session) -> Context | None:
        """Read the focused window at insertion time. None keeps the start context."""
        terms = list(session.context.dictionary_context) if session.context else []
        try:
            fresh = self._context_provider.snapshot(terms)
        except Exception as exc:
            log.warning("Could not refresh the focus context (%s); using the session context", exc)
            return None
        if fresh is None:
            return None
        if not str(getattr(fresh, "app_name", "") or "").strip() and not getattr(fresh, "window_handle", 0):
            # ContextCollector.snapshot() catches read errors and returns an empty
            # Context. Keep the start context so the password-manager guard and
            # window handle are not lost when the read fails.
            log.warning("Focus refresh returned an empty context; using the session context")
            return None
        if not fresh.dictionary_context and terms:
            fresh.dictionary_context = terms
        return fresh

    def _is_current(self, session: _Session) -> bool:
        with self._lock:
            return self._session is session and not self._cancel_token.is_set()

    def _remember(self, session: _Session, text: str, raw: str, latency_ms: int, ok: bool) -> None:
        if self._history is None or not session.cfg.history_enabled:
            return
        try:
            self._history.add(text, raw=raw, app=session.context.app_name, latency_ms=latency_ms, ok=ok)
        except Exception:
            log.exception("Could not save history")

    def _emit_error_and_finish(self, session: _Session, code: str, message: str,
                               retryable: bool, stage: str) -> None:
        self.emit("error", {
            "session": session.id, "code": code, "message": message or code,
            "retryable": bool(retryable), "stage": stage,
        })
        self._finish_if_current(session)

    def _finish_if_current(self, session: _Session) -> None:
        provider = session.provider
        with self._lock:
            if self._session is not session:
                return
            self._session = None
            self._state = SessionState.IDLE
        # A per-session provider (WebSocket) owns a thread; close it in the background.
        # Shared local providers stay open: closing one could race with a new session.
        if provider is not None and getattr(provider, "per_session_close", False):
            try:
                threading.Thread(target=provider.close, daemon=True).start()
            except Exception:
                pass
        self.emit("state", {"state": SessionState.IDLE.value, "session": session.id})
