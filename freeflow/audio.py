"""Microphone capture, WAV chunk encoding and small audio helpers.

Capture always targets 16 kHz mono float32 in memory and 16-bit PCM in WAV
chunks of exactly one second. If a microphone refuses 16 kHz we open it at its
own rate and resample live with a small linear resampler.
"""

from __future__ import annotations

import io
import logging
import math
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = SAMPLE_RATE           # 1.0 s packets
PCM_BYTES_PER_SAMPLE = 2
WAV_HEADER_BYTES = 44


class AudioError(Exception):
    pass


def float_to_pcm16(samples: np.ndarray) -> np.ndarray:
    scaled = np.clip(samples, -1.0, 1.0) * 32767.0
    return np.round(scaled).astype("<i2")


def encode_wav(pcm: np.ndarray) -> bytes:
    """Encode int16 mono 16 kHz PCM as a complete WAV file (44-byte header)."""
    pcm = np.asarray(pcm, dtype="<i2").reshape(-1)
    data = pcm.tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(data)
    return buf.getvalue()


def wav_packet(samples: np.ndarray) -> bytes:
    """Encode float32 samples (already 16 kHz) into one WAV packet."""
    return encode_wav(float_to_pcm16(np.asarray(samples, dtype=np.float32)))


def rms_volume(samples: np.ndarray) -> float:
    """Root-mean-square loudness in 0..1 for display and the wire protocol."""
    x = np.asarray(samples, dtype=np.float32)
    if x.size == 0:
        return 0.0
    value = float(np.sqrt(np.mean(np.square(x), dtype=np.float64)))
    return max(0.0, min(1.0, value))


def resample_linear(samples: np.ndarray, in_rate: int, out_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Whole-buffer linear resampling. Fine for speech at 16 kHz."""
    x = np.asarray(samples, dtype=np.float32)
    if in_rate == out_rate or x.size == 0:
        return x.copy()
    n_out = max(1, int(round(x.size * out_rate / in_rate)))
    positions = np.linspace(0, x.size - 1, n_out, dtype=np.float64)
    return np.interp(positions, np.arange(x.size), x).astype(np.float32)


class StreamingResampler:
    """Convert blocks from a native rate to 16 kHz without clicks.

    Keeps a one-sample overlap and a fractional read cursor between blocks.
    """

    def __init__(self, in_rate: int, out_rate: int = SAMPLE_RATE):
        self.in_rate = int(in_rate)
        self.out_rate = int(out_rate)
        self._buf = np.zeros(0, dtype=np.float32)
        self._pos = 0.0
        self._step = self.in_rate / float(self.out_rate)

    def feed(self, block: np.ndarray) -> np.ndarray:
        block = np.asarray(block, dtype=np.float32).reshape(-1)
        if block.size == 0:
            return np.zeros(0, dtype=np.float32)
        if self._buf.size:
            self._buf = np.concatenate([self._buf, block])
        else:
            self._buf = block
        if self._buf.size < 2:
            return np.zeros(0, dtype=np.float32)
        last_pos = self._buf.size - 1
        if self._pos > last_pos:
            return np.zeros(0, dtype=np.float32)
        count = int(math.floor((last_pos - self._pos) / self._step)) + 1
        idx = self._pos + np.arange(count, dtype=np.float64) * self._step
        out = np.interp(idx, np.arange(self._buf.size), self._buf).astype(np.float32)
        self._pos = idx[-1] + self._step
        # Keep one sample before the cursor for interpolation continuity.
        keep_from = max(0, int(math.floor(self._pos)) - 1)
        if keep_from > 0:
            self._buf = self._buf[keep_from:]
            self._pos -= keep_from
        return out


def load_wav_file(path: str | Path) -> np.ndarray:
    """Load a WAV file as 16 kHz mono float32. Other formats go through ffmpeg."""
    path = Path(path)
    try:
        with wave.open(str(path), "rb") as w:
            channels = w.getnchannels()
            width = w.getsampwidth()
            rate = w.getframerate()
            frames = w.readframes(w.getnframes())
        if width == 2:
            audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
        elif width == 1:
            audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        elif width == 4:
            audio = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648.0
        else:
            raise AudioError(f"Unsupported WAV sample width: {width}")
        if channels > 1:
            audio = audio.reshape(-1, channels).mean(axis=1)
        return resample_linear(audio, rate)
    except wave.Error:
        return _load_with_ffmpeg(path)


def _load_with_ffmpeg(path: Path) -> np.ndarray:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise AudioError("File is not a PCM WAV and ffmpeg was not found on PATH")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "decoded.wav"
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-sample_fmt", "s16", str(out)],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0 or not out.exists():
            raise AudioError(f"ffmpeg could not decode the file: {proc.stderr.strip()[:200]}")
        with wave.open(str(out), "rb") as w:
            frames = w.readframes(w.getnframes())
        return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


def list_input_devices() -> list[dict]:
    """Return input devices as {index, name, samplerate, channels}."""
    try:
        import sounddevice as sd

        devices = []
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels", 0)) > 0:
                devices.append(
                    {
                        "index": idx,
                        "name": str(dev.get("name", f"Device {idx}")),
                        "samplerate": int(dev.get("default_samplerate", 48000)),
                        "channels": int(dev.get("max_input_channels", 1)),
                    }
                )
        return devices
    except Exception as exc:  # sounddevice or PortAudio missing
        log.warning("Could not list input devices: %s", exc)
        return []


def resolve_input_device(spec: int | str | None) -> int | None:
    """Turn config (None, index or name substring) into a device index."""
    if spec is None or spec == "":
        return None
    if isinstance(spec, int):
        return spec
    try:
        import sounddevice as sd

        matches = sd.query_devices(spec)
        if isinstance(matches, dict):
            return int(matches["index"]) if "index" in matches else None
    except Exception:
        pass
    for dev in list_input_devices():
        if str(spec).lower() in dev["name"].lower():
            return int(dev["index"])
    raise AudioError(f"Input device not found: {spec}")


class AudioCapture:
    """Record 16 kHz mono audio until stop().

    Callbacks (all optional):
      on_level(volume)                     about 20 times per second
      on_chunk(position, wav_bytes, volume, duration_seconds)  every 1.0 s
      on_max_duration()                    once when max_seconds is reached
    """

    def __init__(
        self,
        device: int | str | None = None,
        max_seconds: int = 120,
        on_level: Callable[[float], None] | None = None,
        on_chunk: Callable[[int, bytes, float, float], None] | None = None,
        on_max_duration: Callable[[], None] | None = None,
    ):
        self.device_spec = device
        self.max_seconds = max_seconds
        self.on_level = on_level
        self.on_chunk = on_chunk
        self.on_max_duration = on_max_duration

        self._stream = None
        self._lock = threading.Lock()
        self._audio = np.zeros(0, dtype=np.float32)
        self._native_rate = SAMPLE_RATE
        self._resampler: StreamingResampler | None = None
        self._chunk_buf = np.zeros(0, dtype=np.float32)
        self._samples_16k = 0
        self._chunk_index = 0
        self._last_level_emit = 0.0
        self._max_fired = False
        self._recording = False
        self._paused = False
        self._device_index: int | None = None
        self.error: str | None = None

    # -- public API ------------------------------------------------------
    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        """Pause or resume: paused audio is not recorded or sent anywhere."""
        with self._lock:
            self._paused = bool(paused)

    def start(self) -> None:
        try:
            import sounddevice as sd
        except Exception as exc:
            raise AudioError(f"Audio library is not available: {exc}") from exc

        device = resolve_input_device(self.device_spec)
        self._device_index = device
        self._reset_state()
        info = sd.query_devices(device, "input") if device is not None else sd.query_devices(kind="input")
        if device is None:
            # sd.query_devices(kind='input') has no index; find the default input
            try:
                default = sd.default.device[0]
                device = int(default) if default is not None and int(default) >= 0 else None
            except Exception:
                device = None
            self._device_index = device
            if device is not None:
                info = sd.query_devices(device)
        native = int(round(float(info.get("default_samplerate") or 48000)))
        errors: list[str] = []

        # Prefer opening directly at 16 kHz.
        stream = None
        for rate in (SAMPLE_RATE, native):
            try:
                stream = self._open_stream(sd, device, rate)
                self._native_rate = rate
                self._resampler = None if rate == SAMPLE_RATE else StreamingResampler(rate)
                break
            except Exception as exc:
                errors.append(f"{rate} Hz: {exc}")
                stream = None
        if stream is None:
            raise AudioError("Could not open the microphone (" + "; ".join(errors) + ")")
        self._stream = stream
        self._recording = True
        try:
            stream.start()
        except Exception as exc:
            self._recording = False
            try:
                stream.close()
            except Exception:
                pass
            self._stream = None
            raise AudioError(f"Could not start the microphone: {exc}") from exc
        log.info("Capture started on device %s at %s Hz", self._device_index, self._native_rate)

    def _open_stream(self, sd, device, rate: int):
        blocksize = max(160, int(rate * 0.02))
        return sd.InputStream(
            samplerate=rate,
            channels=1,
            dtype="float32",
            blocksize=blocksize,
            device=device,
            callback=self._audio_callback,
        )

    def stop(self) -> np.ndarray:
        """Stop capture and return all recorded 16 kHz mono float32 samples."""
        with self._lock:
            self._recording = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        with self._lock:
            return self._audio.copy()

    def close(self) -> None:
        try:
            self.stop()
        except Exception:
            pass

    def snapshot(self) -> np.ndarray:
        """Copy of the audio recorded so far (safe to call from other threads)."""
        with self._lock:
            return self._audio.copy()

    def elapsed_seconds(self) -> float:
        with self._lock:
            return len(self._audio) / float(SAMPLE_RATE)

    # -- internals -------------------------------------------------------
    def _reset_state(self) -> None:
        self._audio = np.zeros(0, dtype=np.float32)
        self._chunk_buf = np.zeros(0, dtype=np.float32)
        self._samples_16k = 0
        self._chunk_index = 0
        self._last_level_emit = 0.0
        self._max_fired = False
        self._paused = False
        self.error = None

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if status:
            log.debug("Audio status: %s", status)
        try:
            block = np.asarray(indata[:, 0], dtype=np.float32).copy()
            if self._resampler is not None:
                block = self._resampler.feed(block)
            if block.size:
                self._process_block(block)
        except Exception:  # pragma: no cover - keep the audio callback alive
            log.exception("Audio callback failed")

    def _process_block(self, block: np.ndarray) -> None:
        now = time.monotonic()
        with self._lock:
            if not self._recording or self._paused:
                return
            self._audio = np.concatenate([self._audio, block]) if self._audio.size else block.copy()
            self._samples_16k += block.size
            self._chunk_buf = np.concatenate([self._chunk_buf, block]) if self._chunk_buf.size else block.copy()
            chunks: list[tuple[int, bytes, float, float]] = []
            while self._chunk_buf.size >= CHUNK_SAMPLES:
                chunk = self._chunk_buf[:CHUNK_SAMPLES]
                self._chunk_buf = self._chunk_buf[CHUNK_SAMPLES:]
                vol = rms_volume(chunk)
                chunks.append((self._chunk_index, wav_packet(chunk), vol, CHUNK_SAMPLES / SAMPLE_RATE))
                self._chunk_index += 1
            level = rms_volume(self._audio[-int(SAMPLE_RATE * 0.1):]) if self._audio.size else 0.0
            elapsed = self._samples_16k / float(SAMPLE_RATE)
            fire_max = (not self._max_fired) and elapsed >= self.max_seconds
            if fire_max:
                self._max_fired = True
        if self.on_level is not None and now - self._last_level_emit >= 0.05:
            self._last_level_emit = now
            try:
                self.on_level(level)
            except Exception:
                log.exception("on_level callback failed")
        if self.on_chunk is not None:
            for pos, wav, vol, dur in chunks:
                try:
                    self.on_chunk(pos, wav, vol, dur)
                except Exception:
                    log.exception("on_chunk callback failed")
        if fire_max and self.on_max_duration is not None:
            try:
                self.on_max_duration()
            except Exception:
                log.exception("on_max_duration callback failed")


def test_microphone(device_spec: int | str | None = None, seconds: float = 1.0) -> dict:
    """Record a short sample and return the loudest level, for the welcome guide."""
    seconds = max(0.5, min(2.0, float(seconds or 1.0)))
    peak = {"value": 0.0}

    def on_level(level: float) -> None:
        peak["value"] = max(peak["value"], float(level))

    capture = AudioCapture(device=device_spec, max_seconds=max(2, int(seconds) + 1), on_level=on_level)
    try:
        capture.start()
        time.sleep(seconds)
        capture.stop()
        return {"ok": True, "level": round(min(1.0, peak["value"]), 3), "seconds": seconds, "error": ""}
    except Exception as exc:
        try:
            capture.close()
        except Exception:
            pass
        return {"ok": False, "level": 0.0, "seconds": seconds, "error": str(exc)}
