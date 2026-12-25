import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from freeflow.audio import (
    CHUNK_SAMPLES,
    SAMPLE_RATE,
    AudioCapture,
    StreamingResampler,
    encode_wav,
    float_to_pcm16,
    load_wav_file,
    resample_linear,
    rms_volume,
    wav_packet,
)


class AudioHelperTests(unittest.TestCase):
    def test_encode_wav_header_and_size(self):
        samples = np.zeros(CHUNK_SAMPLES, dtype=np.float32)
        data = encode_wav(float_to_pcm16(samples))
        self.assertEqual(len(data), 44 + CHUNK_SAMPLES * 2)
        self.assertEqual(data[:4], b"RIFF")
        self.assertEqual(data[8:12], b"WAVE")
        with wave.open(__import__("io").BytesIO(data), "rb") as w:
            self.assertEqual(w.getnchannels(), 1)
            self.assertEqual(w.getsampwidth(), 2)
            self.assertEqual(w.getframerate(), 16000)
            self.assertEqual(w.getnframes(), 16000)

    def test_rms_volume(self):
        self.assertEqual(rms_volume(np.zeros(100, dtype=np.float32)), 0.0)
        self.assertAlmostEqual(rms_volume(np.ones(100, dtype=np.float32)), 1.0, places=5)
        self.assertAlmostEqual(rms_volume(np.full(100, 0.5, dtype=np.float32)), 0.5, places=5)
        # Clipping is capped at 1.0
        self.assertEqual(rms_volume(np.full(10, 3.0, dtype=np.float32)), 1.0)

    def test_resample_length(self):
        x = np.sin(np.linspace(0, 100, 48000)).astype(np.float32)
        y = resample_linear(x, 48000, 16000)
        self.assertEqual(len(y), 16000)
        self.assertEqual(len(resample_linear(x, 16000, 16000)), 48000)

    def test_streaming_resampler_matches_length(self):
        rng = np.random.default_rng(1)
        x = rng.standard_normal(48000).astype(np.float32) * 0.1
        r = StreamingResampler(48000)
        out = [r.feed(x[i:i + 960]) for i in range(0, len(x), 960)]
        y = np.concatenate(out)
        self.assertGreaterEqual(len(y), 15990)
        self.assertLessEqual(len(y), 16010)

    def test_load_wav_file_resamples_stereo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tone.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(44100)
                frames = np.zeros((44100, 2), dtype="<i2")
                frames[:, 0] = 1000
                frames[:, 1] = 1000
                w.writeframes(frames.tobytes())
            audio = load_wav_file(path)
            self.assertEqual(len(audio), 16000)
            self.assertAlmostEqual(float(audio[100]), 1000 / 32768.0, places=3)


class AudioCaptureTests(unittest.TestCase):
    def make_capture(self, max_seconds=120):
        levels, chunks, maxed = [], [], []
        cap = AudioCapture(
            device=None, max_seconds=max_seconds,
            on_level=levels.append,
            on_chunk=lambda pos, wav, vol, dur: chunks.append((pos, wav, vol, dur)),
            on_max_duration=lambda: maxed.append(True),
        )
        cap._recording = True
        return cap, levels, chunks, maxed

    def test_chunks_are_exact_one_second_wav(self):
        cap, levels, chunks, maxed = self.make_capture()
        block = np.full(320, 0.25, dtype=np.float32)
        for _ in range(50 * 2 + 25):  # 2.5 s in 20 ms blocks
            cap._process_block(block)
        self.assertEqual(len(chunks), 2)
        self.assertEqual([c[0] for c in chunks], [0, 1])
        for pos, wav, vol, dur in chunks:
            self.assertEqual(len(wav), 44 + 32000)
            self.assertEqual(dur, 1.0)
            self.assertAlmostEqual(vol, 0.25, places=3)
        audio = cap.stop()
        self.assertEqual(len(audio), 40000)
        self.assertTrue(levels)

    def test_max_duration_fires_once(self):
        cap, levels, chunks, maxed = self.make_capture(max_seconds=1)
        block = np.full(320, 0.1, dtype=np.float32)
        for _ in range(75):  # 1.5 s
            cap._process_block(block)
        self.assertEqual(len(maxed), 1)
        self.assertEqual(len(chunks), 1)

    def test_stop_after_stop_returns_same_audio(self):
        cap, levels, chunks, maxed = self.make_capture()
        block = np.full(320, 0.1, dtype=np.float32)
        for _ in range(50):
            cap._process_block(block)
        a1 = cap.stop()
        a2 = cap.stop()
        self.assertEqual(len(a1), 16000)
        self.assertEqual(len(a1), len(a2))

    def test_blocks_after_stop_are_ignored(self):
        cap, levels, chunks, maxed = self.make_capture()
        cap._process_block(np.ones(320, dtype=np.float32) * 0.1)
        cap.stop()
        cap._process_block(np.ones(320, dtype=np.float32) * 0.1)
        self.assertEqual(len(cap.snapshot()), 320)


if __name__ == "__main__":
    unittest.main()
