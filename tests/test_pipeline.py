import threading
import time
import unittest

import numpy as np

from freeflow.audio import AudioError, wav_packet
from freeflow.cleanup import TextCleaner
from freeflow.config import Config
from freeflow.history import History
from freeflow.models import AsrError, Context, InsertResult, Transcript
from freeflow.inject import TextInjector
from freeflow.pipeline import DictationEngine
import tempfile
from pathlib import Path


class FakeCapture:
    def __init__(self, device=None, max_seconds=120, on_level=None, on_chunk=None, on_max_duration=None,
                 audio=None, fail=False):
        self.audio = audio if audio is not None else np.full(32000, 0.2, dtype=np.float32)
        self.on_level = on_level
        self.on_chunk = on_chunk
        self.on_max_duration = on_max_duration
        self.fail = fail
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self):
        if self.fail:
            raise AudioError("No microphone found")
        self.started = True
        for i in range(len(self.audio) // 16000):
            chunk = self.audio[i * 16000:(i + 1) * 16000]
            if self.on_chunk:
                self.on_chunk(i, wav_packet(chunk), 0.2, 1.0)
        if self.on_level:
            self.on_level(0.2)

    def snapshot(self):
        return self.audio.copy()

    def stop(self):
        self.stopped = True
        return self.audio

    def close(self):
        self.closed = True
        self.stopped = True


class FakeAsr:
    def __init__(self, text="um hello there", error=None, partial="hello", finish_delay=0.0):
        self.text = text
        self.error = error
        self.partial = partial
        self.finish_delay = finish_delay
        self.context = None
        self.on_partial = None
        self.chunks = []
        self.finish_audio = None
        self.chunks_sent = None
        self.cancelled = False

    def start(self, context, on_partial=None, audio_source=None):
        self.context = context
        self.on_partial = on_partial
        if on_partial and self.partial:
            on_partial(self.partial)

    def send_chunk(self, position, wav_bytes, volume, duration):
        self.chunks.append((position, len(wav_bytes), volume, duration))

    def finish(self, audio, chunks_sent=0):
        self.finish_audio = audio
        self.chunks_sent = chunks_sent
        if self.finish_delay:
            time.sleep(self.finish_delay)
        if self.error is not None:
            raise self.error
        return Transcript(self.text, "en", "fake")

    def cancel(self):
        self.cancelled = True

    def close(self):
        self.cancelled = True


class FakeInjector:
    def __init__(self, ok=True, message=""):
        self.ok = ok
        self.message = message
        self.calls = []

    def insert(self, text, context=None, method="auto", restore=True, paste_delay_ms=60, restore_delay_ms=250):
        self.calls.append({"text": text, "context": context, "method": method})
        return InsertResult(self.ok, "clipboard" if self.ok else "blocked", "" if self.ok else self.message)


class FakeContext:
    def __init__(self, app="notepad", restricted=False):
        self.app = app
        self.restricted = restricted
        self.requests = []

    def snapshot(self, dictionary_terms=()):
        self.requests.append(list(dictionary_terms))
        return Context(app_name=self.app, app_type="other", restricted=self.restricted,
                       dictionary_context=list(dictionary_terms))


class SlowCleaner:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()

    def clean(self, raw, cfg, context=None):
        self.started.set()
        self.release.wait(2.0)
        return "cleaned text"


class FailingCleaner:
    def clean(self, raw, cfg, context=None):
        raise RuntimeError("cleanup exploded")


class EmptyCleaner:
    def clean(self, raw, cfg, context=None):
        return "   "


class EngineTestCase(unittest.TestCase):
    def build(self, asr=None, injector=None, cleaner=None, cfg=None, capture_audio=None,
              capture_fail=False, history=None, context=None):
        cfg = cfg or Config()
        self.cfg = cfg
        self.asr = asr or FakeAsr()
        self.injector = injector or FakeInjector()
        self.cleaner = cleaner or TextCleaner()
        self.context = context or FakeContext()
        self.history = history
        self.events = []
        self.captures = []
        audio = capture_audio

        def capture_factory(**kwargs):
            cap = FakeCapture(audio=audio, fail=capture_fail, **kwargs)
            self.captures.append(cap)
            return cap

        self.engine = DictationEngine(
            get_config=lambda: self.cfg,
            asr_factory=lambda c: self.asr,
            cleaner=self.cleaner,
            injector=self.injector,
            context_provider=self.context,
            history=history,
            on_event=lambda kind, payload: self.events.append((kind, dict(payload))),
            capture_factory=capture_factory,
        )
        return self.engine

    def kinds(self):
        return [k for k, _ in self.events]

    def states(self):
        return [p["state"] for k, p in self.events if k == "state"]


class PipelineHappyPathTests(EngineTestCase):
    def test_full_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "history.jsonl", 10)
            cfg = Config()
            cfg.dictionary = {"kubenetes": "Kubernetes"}
            audio = np.full(16000 * 2, 0.2, dtype=np.float32)
            asr = FakeAsr(text="um hello there")
            self.build(asr=asr, cfg=cfg, capture_audio=audio, history=history)
            self.assertTrue(self.engine.start(hands_free=False))
            self.assertEqual(self.engine.state.value, "recording")
            self.assertTrue(self.engine.commit())
            self.assertTrue(self.engine.wait_idle(5.0))
            self.assertEqual(self.engine.state.value, "idle")

            self.assertEqual(len(self.injector.calls), 1)
            self.assertEqual(self.injector.calls[0]["text"], "Hello there")
            self.assertEqual([c[0] for c in asr.chunks], [0, 1])
            self.assertEqual(asr.chunks_sent, 2)
            self.assertEqual(len(asr.finish_audio), 16000 * 2)
            # clean output, context terms, partial preview
            self.assertEqual(asr.context.app_name, "notepad")
            self.assertEqual(asr.context.dictionary_context, ["Kubernetes"])
            partials = [p["text"] for k, p in self.events if k == "partial"]
            self.assertEqual(partials, ["hello"])
            self.assertEqual(self.states(), ["recording", "committing", "inserting", "idle"])
            results = [p for k, p in self.events if k == "result"]
            self.assertEqual(len(results), 1)
            self.assertTrue(results[0]["ok"])
            self.assertEqual(results[0]["text"], "Hello there")
            self.assertEqual(results[0]["method"], "clipboard")
            self.assertGreaterEqual(results[0]["latency_ms"], 0)
            self.assertEqual(results[0]["words"], 2)
            self.assertGreaterEqual(results[0]["duration_ms"], 0)
            self.assertIn("wpm", results[0])
            entries = history.recent()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["text"], "Hello there")
            self.assertEqual(entries[0]["raw"], "um hello there")
            self.assertTrue(entries[0]["ok"])
            self.assertEqual(entries[0]["words"], 2)
            self.assertEqual(entries[0]["duration_ms"], results[0]["duration_ms"])
            self.assertEqual(entries[0]["wpm"], results[0]["wpm"])
            self.assertTrue(self.captures[0].stopped)

    def test_pace_is_measured_from_press_to_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "history.jsonl", 10)
            self.build(asr=FakeAsr(text="Please send the notes to the team today"), history=history)
            self.engine.start()
            # Pretend the user spoke for about two seconds before releasing.
            self.engine._session.started_at = time.perf_counter() - 2.0
            self.engine.commit()
            self.assertTrue(self.engine.wait_idle(5.0))
            result = [p for k, p in self.events if k == "result"][0]
            self.assertEqual(result["text"], "Please send the notes to the team today")
            self.assertEqual(result["words"], 8)
            self.assertGreaterEqual(result["duration_ms"], 1900)
            self.assertLess(result["duration_ms"], 4000)
            self.assertGreaterEqual(result["wpm"], 120)
            self.assertLessEqual(result["wpm"], 260)
            entry = history.recent()[0]
            self.assertEqual(entry["words"], 8)
            self.assertEqual(entry["duration_ms"], result["duration_ms"])
            self.assertEqual(entry["wpm"], result["wpm"])
            self.assertGreater(entry["wpm"], 0)


    def test_mark_hands_free(self):
        self.build()
        self.engine.start(hands_free=False)
        self.assertFalse(self.engine._session.hands_free)
        self.engine.mark_hands_free()
        self.assertTrue(self.engine._session.hands_free)
        self.engine.cancel()
        self.engine.mark_hands_free()  # idle: no-op

    def test_history_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "history.jsonl", 10)
            cfg = Config()
            cfg.history_enabled = False
            self.build(cfg=cfg, history=history)
            self.engine.start()
            self.engine.commit()
            self.assertTrue(self.engine.wait_idle(5.0))
            self.assertEqual(history.recent(), [])

    def test_cleanup_disabled_inserts_raw(self):
        cfg = Config()
        cfg.cleanup_enabled = False
        self.build(asr=FakeAsr(text="um, hello there"), cfg=cfg)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls[0]["text"], "um, hello there")

    def test_filler_only_speech_is_no_speech(self):
        self.build(asr=FakeAsr(text="um, uh"), cfg=Config())
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls, [])
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(errors[-1]["code"], "NO_SPEECH")
        self.assertEqual(errors[-1]["stage"], "cleanup")
        self.assertEqual(self.engine.state.value, "idle")

    def test_snippet_is_expanded(self):
        cfg = Config()
        cfg.snippets = {"my email signature": "Best,\nAlex"}
        self.build(asr=FakeAsr(text="my email signature"), cfg=cfg)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls[0]["text"], "Best,\nAlex")

    def test_start_twice_is_ignored_and_commit_when_idle_fails(self):
        self.build()
        self.assertFalse(self.engine.commit())
        self.assertTrue(self.engine.start())
        self.assertFalse(self.engine.start())
        self.assertTrue(self.engine.commit())
        self.assertFalse(self.engine.commit())
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertFalse(self.engine.commit())


class PipelineErrorTests(EngineTestCase):
    def test_asr_error_no_insert(self):
        asr = FakeAsr(error=AsrError("FINAL_TIMEOUT", "took too long", retryable=True))
        self.build(asr=asr)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls, [])
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "FINAL_TIMEOUT")
        self.assertTrue(errors[0]["retryable"])
        self.assertEqual(errors[0]["stage"], "asr")
        self.assertEqual(self.states(), ["recording", "committing", "idle"])

    def test_unexpected_asr_exception(self):
        class CrashAsr(FakeAsr):
            def finish(self, audio, chunks_sent=0):
                raise OSError("socket died")

        self.build(asr=CrashAsr())
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(errors[0]["code"], "ASR_FAILED")
        self.assertTrue(errors[0]["retryable"])
        self.assertEqual(self.injector.calls, [])

    def test_empty_transcript_is_no_speech(self):
        self.build(asr=FakeAsr(text="   "))
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(errors[0]["code"], "NO_SPEECH")
        self.assertEqual(self.injector.calls, [])
        self.assertEqual(self.engine.state.value, "idle")

    def test_injector_failure_reports_and_stores_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "h.jsonl", 10)
            injector = FakeInjector(ok=False, message="Target app is elevated.")
            self.build(injector=injector, history=history)
            self.engine.start()
            self.engine.commit()
            self.assertTrue(self.engine.wait_idle(5.0))
            results = [p for k, p in self.events if k == "result"]
            self.assertEqual(len(results), 1)
            self.assertFalse(results[0]["ok"])
            self.assertEqual(results[0]["message"], "Target app is elevated.")
            self.assertEqual(results[0]["text"], "Hello there")
            self.assertFalse(history.recent()[0]["ok"])
            self.assertEqual(self.engine.state.value, "idle")

    def test_capture_start_failure_cancels_provider(self):
        self.build(capture_fail=True)
        self.assertFalse(self.engine.start())
        self.assertTrue(self.asr.cancelled)
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(errors[0]["code"], "MIC_ERROR")
        self.assertEqual(errors[0]["stage"], "capture")
        self.assertEqual(self.engine.state.value, "idle")
        self.assertEqual(self.states()[-1], "idle")
        self.assertEqual(self.injector.calls, [])

    def test_provider_factory_failure(self):
        self.build()
        self.engine._asr_factory = lambda cfg: (_ for _ in ()).throw(RuntimeError("no provider"))
        self.assertFalse(self.engine.start())
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(errors[0]["code"], "ASR_UNAVAILABLE")
        self.assertEqual(self.engine.state.value, "idle")

    def test_cleanup_crash_falls_back_to_raw(self):
        self.build(cleaner=FailingCleaner())
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls[0]["text"], "um hello there")

    def test_cleanup_empty_is_no_speech(self):
        self.build(cleaner=EmptyCleaner())
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls, [])
        errors = [p for k, p in self.events if k == "error"]
        self.assertEqual(errors[-1]["code"], "NO_SPEECH")


class PipelineCancelTests(EngineTestCase):
    def test_cancel_while_recording(self):
        self.build()
        self.engine.start()
        self.assertTrue(self.engine.cancel())
        self.assertEqual(self.engine.state.value, "idle")
        self.assertFalse(self.engine.commit())
        self.assertTrue(self.asr.cancelled)
        self.assertTrue(self.captures[0].closed)
        self.assertEqual(self.injector.calls, [])
        self.assertIn("cancelled", [p for k, p in self.events if k == "state"][-1])
        self.assertFalse(self.engine.cancel())

    def test_cancel_during_cleanup_prevents_insert(self):
        cleaner = SlowCleaner()
        self.build(cleaner=cleaner)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(cleaner.started.wait(2.0))
        self.assertTrue(self.engine.cancel())
        cleaner.release.set()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls, [])
        self.assertEqual([p for k, p in self.events if k == "result"], [])
        self.assertEqual(self.engine.state.value, "idle")

    def test_cancel_during_asr(self):
        asr = FakeAsr(finish_delay=0.4)
        self.build(asr=asr)
        self.engine.start()
        self.engine.commit()
        time.sleep(0.05)
        self.assertTrue(self.engine.cancel())
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls, [])
        self.assertEqual([p for k, p in self.events if k == "result"], [])

    def test_restricted_context_passed_to_injector(self):
        ctx = FakeContext(app="1Password", restricted=True)
        self.build(context=ctx)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertTrue(self.injector.calls[0]["context"].restricted)


class SequenceContext:
    """Returns a different foreground window on each snapshot call."""

    def __init__(self, snapshots):
        self.snapshots = list(snapshots)
        self.calls = 0

    def snapshot(self, dictionary_terms=()):
        index = min(self.calls, len(self.snapshots) - 1)
        self.calls += 1
        app, restricted, handle = self.snapshots[index]
        return Context(app_name=app, app_type="other", restricted=restricted,
                       window_handle=handle, dictionary_context=list(dictionary_terms))


class PipelineFocusTests(EngineTestCase):
    def test_insert_follows_text_box_clicked_while_speaking(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "history.jsonl", 10)
            # Started from FreeFlow's own Hub, then the user clicked a Freebuff text box.
            ctx = SequenceContext([("FreeFlow", False, 111), ("Freebuff", False, 222)])
            self.build(context=ctx, history=history)
            self.engine.start(hands_free=True)
            self.engine.commit()
            self.assertTrue(self.engine.wait_idle(5.0))
            self.assertEqual(ctx.calls, 2)
            used = self.injector.calls[0]["context"]
            self.assertEqual(used.app_name, "Freebuff")
            self.assertEqual(used.window_handle, 222)
            results = [p for k, p in self.events if k == "result"]
            self.assertTrue(results[0]["ok"])
            self.assertEqual(history.recent()[0]["app"], "Freebuff")

    def test_clicking_password_manager_while_speaking_blocks_insert(self):
        ctx = SequenceContext([("Notepad", False, 111), ("1Password", True, 222)])
        injector = TextInjector()
        blocked = []

        def block_with_clipboard(text, reason):
            blocked.append((text, reason))
            return InsertResult(False, "blocked", reason)

        # Use the real guard in TextInjector.insert, without touching the real clipboard.
        injector._block_with_clipboard = block_with_clipboard
        self.build(injector=injector, context=ctx)
        self.engine.start(hands_free=True)
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(ctx.calls, 2)
        self.assertEqual(len(blocked), 1)
        self.assertEqual(blocked[0][0], "Hello there")
        self.assertIn("password manager", blocked[0][1].lower())
        results = [p for k, p in self.events if k == "result"]
        self.assertFalse(results[0]["ok"])
        self.assertEqual(results[0]["method"], "blocked")

    def test_refresh_failure_keeps_start_context(self):
        class FlakyContext:
            def __init__(self):
                self.calls = 0

            def snapshot(self, dictionary_terms=()):
                self.calls += 1
                if self.calls == 1:
                    return Context(app_name="Notepad", window_handle=111,
                                   dictionary_context=list(dictionary_terms))
                raise RuntimeError("foreground read failed")

        ctx = FlakyContext()
        self.build(context=ctx)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(ctx.calls, 2)
        used = self.injector.calls[0]["context"]
        self.assertEqual(used.app_name, "Notepad")
        self.assertEqual(used.window_handle, 111)
        self.assertTrue(any(k == "result" and p["ok"] for k, p in self.events))

    def test_empty_refresh_snapshot_keeps_start_context(self):
        class EmptyAfterStart:
            def __init__(self):
                self.calls = 0

            def snapshot(self, dictionary_terms=()):
                self.calls += 1
                if self.calls == 1:
                    return Context(app_name="Notepad", window_handle=111,
                                   dictionary_context=list(dictionary_terms))
                # ContextCollector.snapshot() returns an empty Context when the foreground read fails.
                return Context(dictionary_context=list(dictionary_terms))

        ctx = EmptyAfterStart()
        self.build(context=ctx)
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(ctx.calls, 2)
        used = self.injector.calls[0]["context"]
        self.assertEqual(used.app_name, "Notepad")
        self.assertEqual(used.window_handle, 111)
        self.assertTrue(any(k == "result" and p["ok"] for k, p in self.events))


class SpeedTestHistoryTests(EngineTestCase):
    def test_suppressed_dictation_is_not_saved_and_next_one_is(self):
        # The fair speed test sets suppression before its dictation round, so the
        # test passage never lands in History or changes Insights.
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "history.jsonl", 10)
            audio = np.full(16000 * 2, 0.2, dtype=np.float32)
            self.build(asr=FakeAsr(text="the team meets on monday"), capture_audio=audio, history=history)
            self.engine.set_suppress_history(True)
            self.assertTrue(self.engine.start(hands_free=False))
            self.assertTrue(self.engine.commit())
            self.assertTrue(self.engine.wait_idle(5.0))
            self.assertEqual(history.recent(10), [])
            self.assertEqual(len(self.injector.calls), 1)
            # The flag is one-shot: the next normal dictation is saved again.
            self.assertTrue(self.engine.start(hands_free=False))
            self.assertTrue(self.engine.commit())
            self.assertTrue(self.engine.wait_idle(5.0))
            self.assertEqual(len(history.recent(10)), 1)


if __name__ == "__main__":
    unittest.main()
