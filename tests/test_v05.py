"""Tests for the v0.5 features: spoken commands, per-app rules, hands-free
controls, snippet variables, trends, dictionary suggestions, backup/restore
and re-insert."""

from __future__ import annotations

import io
import json
import os
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from freeflow.cleanup import (
    TextCleaner,
    apply_snippets,
    expand_snippet_variables,
    rule_clean,
    snippet_variables,
)
from freeflow.commands import apply_spoken_commands
from freeflow.config import Config, app_key, app_rule_for, load_config
from freeflow.history import History
from freeflow.hotkey import Action, HotkeyStateMachine
from freeflow.insights import build_insights
from freeflow.models import Context, InsertResult, Transcript
from freeflow.pipeline import DictationEngine


class SpokenCommandTests(unittest.TestCase):
    def test_punctuation_commands(self):
        self.assertEqual(apply_spoken_commands("Hello world period"), "Hello world.")
        self.assertEqual(apply_spoken_commands("Wait comma are you sure question mark"),
                         "Wait, are you sure?")
        self.assertEqual(apply_spoken_commands("Great job exclamation mark"), "Great job!")
        self.assertEqual(apply_spoken_commands("One colon two semicolon three"), "One: two; three")

    def test_new_line_and_paragraph(self):
        self.assertEqual(apply_spoken_commands("Line one new line line two"), "Line one\nline two")
        self.assertEqual(apply_spoken_commands("Para one new paragraph para two"), "Para one\n\npara two")

    def test_scratch_that_removes_last_sentence(self):
        self.assertEqual(apply_spoken_commands("First thing. Second thing scratch that"),
                         "First thing.")
        self.assertEqual(apply_spoken_commands("Only thing scratch that"), "")
        self.assertEqual(apply_spoken_commands("First thing. Scratch that second thing"),
                         "second thing")
        self.assertEqual(apply_spoken_commands("Send it to Bob. Delete that send it to Alice."),
                         "send it to Alice.")

    def test_plain_text_unchanged_and_cleanup_integration(self):
        self.assertEqual(apply_spoken_commands("Hello, world!"), "Hello, world!")
        cfg = Config()
        cleaned = rule_clean("Meet at six period bring notes question mark", cfg)
        self.assertEqual(cleaned, "Meet at six. Bring notes?")
        cfg.spoken_commands = False
        self.assertIn("period", rule_clean("Meet at six period", cfg))


class ConfigV05Tests(unittest.TestCase):
    def test_new_defaults_and_normalize(self):
        cfg = Config.from_dict({
            "bar_position": "somewhere",
            "caption_size": "huge",
            "hands_free_auto_stop_ms": 200,
            "app_rules": {
                "Slack.EXE": {"dictionary": {"slack": "Slack"}, "snippets": {"brb": "Be right back"},
                              "insert_method": "type", "junk": 1},
                "bad": "nope",
                "code": {"insert_method": "auto", "dictionary": {"": "x"}},
            },
        })
        self.assertEqual(cfg.bar_position, "right")
        self.assertEqual(cfg.caption_size, "medium")
        self.assertEqual(cfg.hands_free_auto_stop_ms, 0)
        self.assertEqual(cfg.pause_hotkey, "ctrl+shift+p")
        self.assertTrue(cfg.spoken_commands)
        self.assertEqual(cfg.app_rules, {"slack": {"dictionary": {"slack": "Slack"},
                                                   "snippets": {"brb": "Be right back"},
                                                   "insert_method": "type"}})
        self.assertEqual(app_key("C:\\Apps\\Code.exe"), "code")
        self.assertEqual(app_rule_for(cfg, "Slack")["insert_method"], "type")
        self.assertEqual(app_rule_for(cfg, "unknown"), {})

    def test_auto_stop_clamped(self):
        self.assertEqual(Config.from_dict({"hands_free_auto_stop_ms": 1000}).hands_free_auto_stop_ms, 1000)
        self.assertEqual(Config.from_dict({"hands_free_auto_stop_ms": 999999}).hands_free_auto_stop_ms, 15000)

    def test_onboarding_migration(self):
        self.assertFalse(Config().onboarding_done)
        old = Config.from_dict({"hotkey": "ctrl+alt", "model": "base.en"})
        self.assertTrue(old.onboarding_done)  # existing config from an older version
        fresh = Config.from_dict({"onboarding_done": False, "hotkey": "ctrl+alt"})
        self.assertFalse(fresh.onboarding_done)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = Config()
            cfg.app_rules = {"slack": {"insert_method": "clipboard", "dictionary": {"foo": "Foo"}}}
            cfg.onboarding_done = True
            cfg.save(path)
            loaded = load_config(path)
            self.assertEqual(loaded.app_rules, cfg.app_rules)
            self.assertTrue(loaded.onboarding_done)


class SnippetVariableTests(unittest.TestCase):
    def test_variables_expand_and_unknown_stay(self):
        values = {"date": "2026-12-25", "time": "09:30", "day": "Friday",
                  "datetime": "2026-12-25 09:30", "clipboard": "clipped"}
        self.assertEqual(expand_snippet_variables("Date: {date} at {time}", values),
                         "Date: 2026-12-25 at 09:30")
        self.assertEqual(expand_snippet_variables("Paste: {clipboard} {unknown}", values),
                         "Paste: clipped {unknown}")
        self.assertEqual(expand_snippet_variables("{DATE}", values), "2026-12-25")
        keys = snippet_variables(now=datetime(2026, 12, 25, 9, 30).timestamp())
        self.assertEqual(keys["date"], "2026-12-25")
        self.assertEqual(keys["time"], "09:30")

    def test_snippet_expansion_uses_variables(self):
        text = apply_snippets("today is", {"today is": "Today is {date}"},
                              {"date": "2026-12-25"})
        self.assertEqual(text, "Today is 2026-12-25")

    def test_app_rule_dictionary_and_snippets(self):
        cfg = Config()
        cfg.snippets = {"sig": "Best,\nAlex"}
        cfg.dictionary = {"foo": "Foo"}
        cfg.app_rules = {"code": {"dictionary": {"foo": "Bar"}, "snippets": {"imp": "import os"}}}
        context = Context(app_name="Code")
        self.assertEqual(rule_clean("foo", cfg, context), "Bar")
        self.assertEqual(rule_clean("foo", cfg, Context(app_name="Notepad")), "Foo")
        self.assertEqual(rule_clean("imp", cfg, context), "Import os")
        self.assertEqual(rule_clean("sig", cfg, context), "Best,\nAlex")


def ts_on(day: date, hour: int = 12) -> int:
    return int(datetime(day.year, day.month, day.day, hour, 0).timestamp())


class InsightTrendAndSuggestionTests(unittest.TestCase):
    def test_weekly_trends_and_recap(self):
        now_day = date(2026, 3, 18)  # Wednesday
        now = ts_on(now_day, 20)
        monday = now_day - timedelta(days=now_day.weekday())
        rows = [
            {"ts": ts_on(monday, 9), "text": "one two three four", "ok": True,
             "duration_ms": 2000, "wpm": 120},
            {"ts": ts_on(monday + timedelta(days=1), 10), "text": "five six", "ok": True},
            {"ts": ts_on(monday - timedelta(days=2), 11), "text": "old words here", "ok": True},
        ]
        data = build_insights(rows, now=now)
        trends = data["trends"]
        self.assertEqual(len(trends["weeks"]), 8)
        self.assertEqual(trends["this_week"]["words"], 6)
        self.assertEqual(trends["this_week"]["dictations"], 2)
        self.assertEqual(trends["this_week"]["avg_wpm"], 120)
        self.assertEqual(trends["last_week"]["words"], 3)
        self.assertIn("This week: 2 dictations, 6 words", trends["recap"][0])
        self.assertIn("more than last week", trends["recap"][1])

    def test_empty_trends(self):
        data = build_insights([], now=ts_on(date(2026, 3, 18)))
        self.assertEqual(len(data["trends"]["weeks"]), 8)
        self.assertEqual(data["trends"]["recap"], [])
        self.assertEqual(data["dictionary_suggestions"], [])

    def test_dictionary_suggestions(self):
        now = ts_on(date(2026, 3, 18))
        rows = [
            {"ts": now - 30, "text": "I pushed the Docker build to GitHub with the API key.", "ok": True},
            {"ts": now - 20, "text": "Ask Priya to check GitHub and the API today.", "ok": True},
            {"ts": now - 10, "text": "Priya will review the SQL query on Monday.", "ok": True},
            {"ts": now - 5, "text": "The common SQL words are fine.", "ok": True},
        ]
        data = build_insights(rows, now=now, dictionary={"github": "GitHub"})
        words = {item["word"]: item for item in data["dictionary_suggestions"]}
        self.assertIn("API", words)
        self.assertIn("Priya", words)
        self.assertIn("SQL", words)
        self.assertNotIn("GitHub", words)  # already in the dictionary
        self.assertNotIn("Monday", words)  # weekday names are not suggestions
        self.assertNotIn("The", words)
        self.assertGreaterEqual(words["API"]["count"], 2)


class HistoryV05Tests(unittest.TestCase):
    def test_add_lang_and_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = History(Path(tmp) / "history.jsonl", limit=2)
            h.add("one two three", lang="es", duration_ms=2000, wpm=90)
            entry = h.recent(1)[0]
            self.assertEqual(entry["lang"], "es")
            kept = h.replace([
                {"ts": 5, "text": "first", "app": "Slack", "ok": True},
                {"junk": True},
                {"ts": "x", "text": "second", "duration_ms": "bad", "wpm": "-3"},
                {"ts": 9, "text": "third"},
            ])
            self.assertEqual(kept, 2)
            recent = h.recent(10)
            self.assertEqual([e["text"] for e in recent], ["third", "second"])
            self.assertEqual(recent[1]["wpm"], 0)
            self.assertEqual(h.replace([]), 0)
            self.assertEqual(h.recent(), [])


class HotkeyPauseTests(unittest.TestCase):
    def test_pause_action_fires_in_hands_free_only(self):
        clock = {"t": 100.0}
        machine = HotkeyStateMachine("ctrl+alt", "ctrl+alt+space", "esc", clock=lambda: clock["t"],
                                     pause_combo="ctrl+shift+p")
        # Hands-free recording via the hands-free combo.
        machine.on_key_down("ctrl")
        machine.on_key_down("alt")
        start = machine.on_key_down("space")
        self.assertEqual(start.kind, Action.LOCK)
        self.assertTrue(machine.recording)
        for key in ("ctrl", "alt", "space"):
            machine.on_key_up(key)
        machine.on_key_down("ctrl")
        machine.on_key_down("shift")
        action = machine.on_key_down("p")
        self.assertEqual(action.kind, Action.PAUSE)
        for key in ("ctrl", "shift", "p"):
            machine.on_key_up(key)
        # Idle: the pause combo does nothing.
        machine.on_session_end()
        self.assertIsNone(machine.on_key_down("ctrl"))
        self.assertIsNone(machine.on_key_down("shift"))
        self.assertIsNone(machine.on_key_down("p"))
        for key in ("ctrl", "shift", "p"):
            machine.on_key_up(key)


class FakeCapture:
    def __init__(self, device=None, max_seconds=120, on_level=None, on_chunk=None, on_max_duration=None):
        self.on_level = on_level
        self.audio = np.full(16000, 0.2, dtype=np.float32)
        self.started = False
        self.stopped = False
        self.closed = False
        self.pause_calls = []

    def start(self):
        self.started = True
        if self.on_level:
            self.on_level(0.2)

    def snapshot(self):
        return self.audio

    def stop(self):
        self.stopped = True
        return self.audio

    def close(self):
        self.closed = True
        self.stopped = True

    def set_paused(self, paused):
        self.pause_calls.append(bool(paused))


class FakeAsr:
    def __init__(self, text="um hello there", lang="en"):
        self.text = text
        self.lang = lang
        self.context = None
        self.chunks = []

    def start(self, context, on_partial=None, audio_source=None):
        self.context = context

    def send_chunk(self, position, wav_bytes, volume, duration):
        self.chunks.append(position)

    def finish(self, audio, chunks_sent=0):
        return Transcript(self.text, self.lang, "fake")

    def cancel(self):
        pass

    def close(self):
        pass


class FakeInjector:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []

    def insert(self, text, context=None, method="auto", restore=True, paste_delay_ms=60, restore_delay_ms=250):
        self.calls.append({"text": text, "context": context, "method": method})
        return InsertResult(self.ok, "clipboard", "")


class FakeContext:
    def __init__(self, app="notepad"):
        self.app = app

    def snapshot(self, dictionary_terms=()):
        return Context(app_name=self.app, app_type="other", dictionary_context=list(dictionary_terms))


class EngineHarness(unittest.TestCase):
    def build(self, cfg=None, asr=None, injector=None, context=None, history=None):
        self.cfg = cfg or Config()
        self.asr = asr or FakeAsr()
        self.injector = injector or FakeInjector()
        self.events = []
        self.captures = []

        def capture_factory(**kwargs):
            cap = FakeCapture(**kwargs)
            self.captures.append(cap)
            return cap

        self.engine = DictationEngine(
            get_config=lambda: self.cfg,
            asr_factory=lambda c: self.asr,
            cleaner=TextCleaner(),
            injector=self.injector,
            context_provider=context or FakeContext(),
            history=history,
            on_event=lambda kind, payload: self.events.append((kind, dict(payload))),
            capture_factory=capture_factory,
        )
        return self.engine


class PipelineV05Tests(EngineHarness):
    def test_language_recorded_in_result_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "history.jsonl", 10)
            self.build(asr=FakeAsr(text="hello there friend"), history=history)
            self.engine.start()
            self.engine.commit()
            self.assertTrue(self.engine.wait_idle(5.0))
            result = [p for k, p in self.events if k == "result"][0]
            self.assertEqual(result["language"], "en")
            self.assertEqual(history.recent()[0]["lang"], "en")

    def test_auto_stop_after_silence_in_hands_free(self):
        cfg = Config()
        cfg.hands_free_auto_stop_ms = 800
        self.build(cfg=cfg, asr=FakeAsr(text="hello there friend"))
        self.engine.start(hands_free=True)
        deadline = time.time() + 4.0
        while time.time() < deadline and not self.injector.calls:
            time.sleep(0.05)
        self.assertTrue(self.engine.wait_idle(4.0))
        self.assertEqual(self.injector.calls[0]["text"], "Hello there friend")

    def test_auto_stop_disabled_in_push_to_talk(self):
        cfg = Config()
        cfg.hands_free_auto_stop_ms = 800
        self.build(cfg=cfg)
        self.engine.start(hands_free=False)
        time.sleep(1.0)
        self.assertEqual(self.engine.state.value, "recording")
        self.engine.cancel()

    def test_continuous_mode_restarts_after_insert(self):
        cfg = Config()
        cfg.hands_free_continuous = True
        self.build(cfg=cfg, asr=FakeAsr(text="hello there friend"))
        self.engine.start(hands_free=True)
        self.engine.commit()
        deadline = time.time() + 3.0
        while time.time() < deadline and (len(self.captures) < 2 or not self.captures[-1].started or self.engine.state.value != "recording"):
            time.sleep(0.05)
        self.assertEqual(len(self.captures), 2)
        self.assertEqual(self.engine.state.value, "recording")
        self.engine.cancel()
        time.sleep(0.4)
        self.assertEqual(len(self.captures), 2)

    def test_pause_and_resume(self):
        self.build()
        self.assertIsNone(self.engine.toggle_pause())
        self.engine.start(hands_free=True)
        self.assertTrue(self.engine.toggle_pause())
        self.assertTrue(self.engine.paused)
        self.assertEqual(self.captures[0].pause_calls, [True])
        self.assertFalse(self.engine.toggle_pause())
        self.assertFalse(self.engine.paused)
        self.assertEqual(self.captures[0].pause_calls, [True, False])
        paused_events = [p["paused"] for k, p in self.events if k == "paused"]
        self.assertEqual(paused_events, [True, False])
        self.engine.cancel()

    def test_per_app_insert_method_and_context_terms(self):
        cfg = Config()
        cfg.app_rules = {"notepad": {"insert_method": "type", "dictionary": {"note pad": "NotepadX"}}}
        self.build(cfg=cfg, asr=FakeAsr(text="open note pad"), context=FakeContext("notepad"))
        self.engine.start()
        self.engine.commit()
        self.assertTrue(self.engine.wait_idle(5.0))
        self.assertEqual(self.injector.calls[0]["method"], "type")
        self.assertEqual(self.injector.calls[0]["text"], "Open NotepadX")
        self.assertIn("NotepadX", self.asr.context.dictionary_context)


class BridgeV05Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FREEFLOW_HOME")
        os.environ["FREEFLOW_HOME"] = self.tmp.name
        from freeflow.bridge import Bridge

        self.bridge = Bridge(preload=False)
        self.out = io.StringIO()
        self.bridge.set_protocol_stream(self.out)

    def tearDown(self):
        self.bridge.close()
        if self.old_home is None:
            os.environ.pop("FREEFLOW_HOME", None)
        else:
            os.environ["FREEFLOW_HOME"] = self.old_home
        self.tmp.cleanup()

    def request(self, cmd, args=None):
        self.out.seek(0)
        self.out.truncate(0)
        self.bridge.handle({"id": 1, "cmd": cmd, "args": args or {}})
        line = self.out.getvalue().strip().splitlines()[-1]
        return json.loads(line)

    def test_config_update_validates_pause_shortcut(self):
        cfg = self.bridge.config.to_dict()
        cfg["pause_hotkey"] = cfg["hotkey"]
        res = self.request("config.update", {"config": cfg})
        self.assertFalse(res["ok"])
        self.assertIn("Pause shortcut", res["error"])
        cfg["pause_hotkey"] = ""
        res = self.request("config.update", {"config": cfg})
        self.assertTrue(res["ok"], res)

    def test_text_insert_calls_injector(self):
        class Injector:
            def __init__(self):
                self.calls = []

            def insert(self, text, context=None, method="auto", restore=True, paste_delay_ms=60, restore_delay_ms=250):
                self.calls.append((text, method))
                return InsertResult(True, method, "")

        fake = Injector()
        self.bridge.injector = fake
        res = self.request("text.insert", {"text": "Hello again"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(fake.calls, [("Hello again", "auto")])
        res = self.request("text.insert", {"text": "   "})
        self.assertFalse(res["ok"])

    def test_pause_toggle_when_idle(self):
        res = self.request("engine.pause.toggle")
        self.assertTrue(res["ok"])
        self.assertFalse(res["result"]["paused"])

    def test_backup_export_and_restore(self):
        bundle = self.request("data.export")["result"]
        self.assertIn("config", bundle)
        self.assertIn("history", bundle)
        self.assertEqual(bundle["app"], "FreeFlow")
        bundle["config"]["dictionary"] = {"free flow": "FreeFlow"}
        bundle["config"]["onboarding_done"] = True
        bundle["history"] = [
            {"ts": 10, "text": "old dictation", "app": "Slack", "ok": True},
            {"ts": 20, "text": "new dictation", "ok": True, "duration_ms": 2000, "wpm": 90},
        ]
        res = self.request("data.restore", {"data": bundle})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["result"]["history_count"], 2)
        self.assertEqual(self.bridge.config.dictionary, {"free flow": "FreeFlow"})
        self.assertEqual(self.bridge.history.recent(10)[0]["text"], "new dictation")
        bad = self.request("data.restore", {"data": {"history": []}})
        self.assertFalse(bad["ok"])


class UpdateChannelConfigTests(unittest.TestCase):
    def test_update_channel_default_and_clamp(self):
        self.assertEqual(Config().update_channel, "stable")
        self.assertEqual(Config.from_dict({"update_channel": "prerelease"}).update_channel, "prerelease")
        self.assertEqual(Config.from_dict({"update_channel": "nightly"}).update_channel, "stable")

    def test_update_channel_round_trip(self):
        cfg = Config(update_channel="prerelease")
        self.assertEqual(Config.from_dict(cfg.to_dict()).update_channel, "prerelease")


if __name__ == "__main__":
    unittest.main()
