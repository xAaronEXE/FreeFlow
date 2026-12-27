"""Offline speech recognition with faster-whisper (CTranslate2).

The model runs on this computer. Nothing is uploaded. Audio is passed as a
float32 numpy array, so it does not depend on av/ffmpeg for decoding.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import numpy as np

from ..audio import SAMPLE_RATE, rms_volume
from ..models import AsrError, Context, Transcript
from .base import AsrProvider

log = logging.getLogger(__name__)


class LocalWhisperAsr(AsrProvider):
    name = "local"

    def __init__(
        self,
        model: str = "base.en",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str = "en",
        beam_size: int = 1,
        vad_filter: bool = True,
        partial_preview: bool = True,
        partial_interval: float = 1.0,
        use_dictionary_prompt: bool = True,
    ):
        self.model_name = model or "base.en"
        self.device = device or "cpu"
        self.compute_type = compute_type or "int8"
        self.language = (language or "").strip() or None
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        self.partial_preview = partial_preview
        self.partial_interval = partial_interval
        self.use_dictionary_prompt = use_dictionary_prompt

        self._model = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._load_error: str | None = None
        self._partial_stop = threading.Event()
        self._partial_thread: threading.Thread | None = None
        self._on_partial: Callable[[str], None] | None = None
        self._audio_source: Callable[[], np.ndarray] | None = None
        self._prompt: str | None = None
        self._cancelled = threading.Event()
        self._active_lock = threading.Lock()
        self.last_timings: dict[str, float] = {}

    # -- model management -------------------------------------------------
    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Load the model (and download it once on first use). Thread-safe."""
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            try:
                from faster_whisper import WhisperModel
            except Exception as exc:
                self._load_error = f"faster-whisper is not installed: {exc}"
                raise AsrError("MODEL_LOAD_FAILED", self._load_error) from exc
            t0 = time.perf_counter()
            attempts = self._device_attempts()
            errors: list[str] = []
            for device, compute in attempts:
                try:
                    self._model = WhisperModel(self.model_name, device=device, compute_type=compute)
                    self.device = device
                    self.compute_type = compute
                    break
                except Exception as exc:  # CUDA missing, download failure, bad model name
                    errors.append(f"{device}/{compute}: {exc}")
                    log.warning("Speech model attempt failed: %s/%s: %s", device, compute, exc)
            self.last_timings["load_s"] = time.perf_counter() - t0
            if self._model is None:
                self._load_error = "Could not load speech model '" + self.model_name + "'. " + " | ".join(errors)
                raise AsrError("MODEL_LOAD_FAILED", self._load_error)
            self._load_error = None
            log.info("Loaded speech model %s on %s (%s) in %.2fs",
                     self.model_name, self.device, self.compute_type, self.last_timings["load_s"])

    def _device_attempts(self) -> list[tuple[str, str]]:
        wanted = self.device
        compute = self.compute_type
        if wanted == "auto":
            return [("cuda", compute if compute not in ("auto", "") else "float16"),
                    ("cpu", "int8")]
        if wanted == "cuda":
            return [("cuda", compute if compute not in ("auto", "") else "float16"),
                    ("cpu", "int8")]
        return [("cpu", compute if compute not in ("auto", "") else "int8")]

    # -- provider API -----------------------------------------------------
    def start(
        self,
        context: Context,
        on_partial: Callable[[str], None] | None = None,
        audio_source: Callable[[], np.ndarray] | None = None,
    ) -> None:
        self._cancelled.clear()
        self._on_partial = on_partial
        self._audio_source = audio_source
        self._prompt = self._build_prompt(context)
        self._stop_partials()
        if self.partial_preview and on_partial is not None and audio_source is not None:
            self._partial_stop.clear()
            self._partial_thread = threading.Thread(
                target=self._partial_loop, name="freeflow-partial", daemon=True
            )
            self._partial_thread.start()

    def send_chunk(self, position: int, wav_bytes: bytes, volume: float, duration: float) -> None:
        return  # local model uses the full buffer at finish

    def partial_from_audio(self, audio: np.ndarray) -> str:
        """Public helper for previews and tests. Empty string when unsure."""
        self.load()
        if audio is None or audio.size < int(SAMPLE_RATE * 0.3):
            return ""
        if audio.size > SAMPLE_RATE * 12:
            audio = audio[-SAMPLE_RATE * 12:]
        text, _lang = self._transcribe(audio, beam_size=1, use_vad=False, for_partial=True)
        return text

    def finish(self, audio: np.ndarray, chunks_sent: int = 0) -> Transcript:
        self._stop_partials()
        if self._cancelled.is_set():
            return Transcript("")
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if audio.size < int(SAMPLE_RATE * 0.15):
            return Transcript("", self.language or "", f"local:{self.model_name}")
        if rms_volume(audio) < 0.0004:
            # Near-silence makes Whisper hallucinate. Treat it as no speech.
            return Transcript("", self.language or "", f"local:{self.model_name}")
        t0 = time.perf_counter()
        self.load()
        if self._cancelled.is_set():
            return Transcript("")
        text, detected = self._transcribe(audio, beam_size=self.beam_size, use_vad=self.vad_filter)
        self.last_timings["transcribe_s"] = time.perf_counter() - t0
        return Transcript(text, detected or (self.language or ""), f"local:{self.model_name}")

    def cancel(self) -> None:
        self._cancelled.set()
        self._partial_stop.set()
        self._on_partial = None

    def close(self) -> None:
        self.cancel()
        self._stop_partials()

    # -- internals --------------------------------------------------------
    def _build_prompt(self, context: Context | None) -> str | None:
        if not self.use_dictionary_prompt or context is None:
            return None
        terms = [t.strip() for t in context.dictionary_context if t and t.strip()]
        if not terms:
            return None
        seen: list[str] = []
        for term in terms:
            if term not in seen:
                seen.append(term)
        prompt = "Glossary: " + ", ".join(seen[:60]) + "."
        return prompt[:600]

    def _transcribe(
        self, audio: np.ndarray, beam_size: int, use_vad: bool, for_partial: bool = False
    ) -> tuple[str, str]:
        with self._infer_lock:
            model = self._model
            if model is None:
                raise AsrError("MODEL_LOAD_FAILED", self._load_error or "Speech model is not loaded")
            kwargs = dict(
                language=self.language,
                beam_size=max(1, int(beam_size)),
                vad_filter=bool(use_vad),
                condition_on_previous_text=False,
                temperature=0.0,
                without_timestamps=True,
            )
            if self._prompt and not for_partial:
                kwargs["initial_prompt"] = self._prompt
            # CUDA can load the weights before it needs cuBLAS. Consume the
            # lazy segment iterator here so a late failure retries this audio.
            def decode(engine):
                segments, info = engine.transcribe(audio, **kwargs)
                return [seg.text.strip() for seg in segments], info

            try:
                try:
                    parts, info = decode(model)
                except RuntimeError:
                    if self.device != "cuda" or self._cancelled.is_set():
                        raise
                    log.warning("CUDA inference failed. Retrying this recording on CPU/int8.")
                    from faster_whisper import WhisperModel

                    cpu = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                       local_files_only=True)
                    parts, info = decode(cpu)
                    self.device, self.compute_type = "cpu", "int8"
                    self._model = cpu
            except Exception as exc:
                raise AsrError("ASR_FAILED", f"Speech recognition failed: {exc}", retryable=True) from exc
        text = " ".join(p for p in parts if p).strip()
        detected = (getattr(info, "language", None) or self.language or "")
        return text, detected

    def _partial_loop(self) -> None:
        while not self._partial_stop.wait(self.partial_interval):
            if self._cancelled.is_set() or self._on_partial is None or self._audio_source is None:
                continue
            snapshot = self._audio_source()
            if snapshot is None or snapshot.size < int(SAMPLE_RATE * 1.0):
                continue
            if rms_volume(snapshot) < 0.0008:
                continue
            if not self.is_loaded:
                continue
            try:
                text = self.partial_from_audio(snapshot)
            except Exception as exc:
                log.debug("Partial preview failed: %s", exc)
                continue
            if text and not self._partial_stop.is_set() and self._on_partial is not None:
                try:
                    self._on_partial(text)
                except Exception:
                    log.exception("Partial callback failed")

    def _stop_partials(self) -> None:
        self._partial_stop.set()
        thread = self._partial_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._partial_thread = None
