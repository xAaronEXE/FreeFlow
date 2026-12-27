import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from freeflow.asr.local import LocalWhisperAsr
from freeflow.models import AsrError


class InferenceRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.audio = np.full(16000, 0.1, dtype=np.float32)
        self.engine = LocalWhisperAsr(device="cuda", compute_type="float16")
        self.engine._model = Mock()

    @patch("faster_whisper.WhisperModel")
    def test_lazy_failure_replays_audio_once_and_keeps_cpu(self, factory):
        def broken():
            yield SimpleNamespace(text="discard")
            raise RuntimeError("Library cublas64_12.dll is not found")

        gpu = self.engine._model
        gpu.transcribe.return_value = (broken(), None)
        cpu = factory.return_value
        cpu.transcribe.return_value = ([SimpleNamespace(text="recovered")], None)
        self.assertEqual(self.engine.finish(self.audio).text, "recovered")
        self.assertIs(gpu.transcribe.call_args.args[0], cpu.transcribe.call_args.args[0])
        self.assertEqual(gpu.transcribe.call_args.kwargs, cpu.transcribe.call_args.kwargs)
        self.assertEqual(self.engine.partial_from_audio(self.audio), "recovered")
        factory.assert_called_once_with("base.en", device="cpu", compute_type="int8",
                                        local_files_only=True)
        self.assertEqual(cpu.transcribe.call_count, 2)
        self.assertEqual(self.engine.device, "cpu")

    @patch("faster_whisper.WhisperModel")
    def test_cpu_errors_are_reported_without_retry(self, factory):
        self.engine.device = "cpu"
        self.engine._model.transcribe.side_effect = RuntimeError("failed")
        with self.assertRaises(AsrError):
            self.engine.finish(self.audio)
        factory.assert_not_called()
