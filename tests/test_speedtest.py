"""Tests for the user profile, the fair speed test and the typing baseline."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from freeflow.config import Config, load_config, normalize_profile
from freeflow.insights import build_insights, typing_baseline
from freeflow.speedtest import (
    MAX_TYPING_WPM,
    MAX_VOICE_WPM,
    MIN_ACCURACY,
    MIN_TYPING_MS,
    MIN_VOICE_MS,
    PASSAGE_IDS,
    PASSAGES,
    TYPING_WPM_MIN,
    build_record,
    evaluate,
    get_passage,
    next_passage_id,
    normalize_speed_test,
    score_typing,
    score_voice,
    words_for_scoring,
)

MORNING = get_passage("morning")
assert MORNING is not None
N = len(MORNING["text"].split())  # 54 words


def replace_word(text: str, index: int, word: str = "zebra") -> str:
    parts = text.split()
    parts[index] = word
    return " ".join(parts)


def local_ts(day: date, hour: int = 12) -> int:
    return int(datetime(day.year, day.month, day.day, hour, 0).timestamp())


def paced(ts: int, text: str, duration_ms: int, latency_ms: int = 100) -> dict:
    return {
        "ts": ts, "text": text, "raw": text, "app": "Notepad",
        "latency_ms": latency_ms, "ok": True, "duration_ms": duration_ms,
    }


class PassageTests(unittest.TestCase):
    def test_passages_are_fair_and_similar(self):
        self.assertEqual(len(PASSAGES), 3)
        self.assertEqual(len(set(PASSAGE_IDS)), 3)
        for passage in PASSAGES:
            self.assertTrue(passage["id"])
            self.assertTrue(passage["title"])
            words = passage["text"].split()
            self.assertGreaterEqual(len(words), 45)
            self.assertLessEqual(len(words), 65)
            self.assertFalse(any(ch.isdigit() for ch in passage["text"]))
            self.assertEqual(len(words_for_scoring(passage["text"])), len(words))
            for command in ("period", "comma", "colon", "semicolon", "new line", "new paragraph"):
                self.assertNotIn(command, passage["text"].lower())

    def test_lookup_and_next_passage(self):
        self.assertEqual(get_passage("team")["title"], "The team plan")
        self.assertIsNone(get_passage("nope"))
        self.assertIsNone(get_passage(""))
        self.assertEqual(next_passage_id(""), "morning")
        self.assertEqual(next_passage_id("morning"), "team")
        self.assertEqual(next_passage_id("team"), "evening")
        self.assertEqual(next_passage_id("evening"), "morning")
        self.assertEqual(next_passage_id("unknown"), "morning")


class TypingScoreTests(unittest.TestCase):
    def test_exact_passage_scores_sixty_wpm(self):
        result = score_typing(MORNING["text"], MORNING["text"], N * 1000)
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["error"], "")
        self.assertEqual(result["wpm"], 60)
        self.assertEqual(result["accuracy"], 100.0)
        self.assertEqual(result["correct_words"], N)
        self.assertEqual(result["total_words"], N)
        self.assertEqual(result["words"], N)
        self.assertEqual(result["ms"], N * 1000)
        self.assertEqual(result["seconds"], float(N))

    def test_capitals_and_punctuation_do_not_count(self):
        plain = MORNING["text"].lower().replace(",", "").replace(".", "")
        result = score_typing(MORNING["text"], plain, N * 1000)
        self.assertTrue(result["valid"])
        self.assertEqual(result["accuracy"], 100.0)
        self.assertEqual(result["wpm"], 60)

    def test_wrong_word_lowers_accuracy_and_net_wpm(self):
        typed = replace_word(MORNING["text"], 0)
        result = score_typing(MORNING["text"], typed, N * 1000)
        self.assertTrue(result["valid"])
        self.assertEqual(result["correct_words"], N - 1)
        self.assertEqual(result["accuracy"], round(100.0 * (N - 1) / N, 1))
        self.assertEqual(result["wpm"], int(round((N - 1) * 60.0 / N)))

    def test_extra_words_do_not_add_points(self):
        typed = MORNING["text"] + " extra words here"
        result = score_typing(MORNING["text"], typed, N * 1000)
        self.assertTrue(result["valid"])
        self.assertEqual(result["correct_words"], N)
        self.assertEqual(result["words"], N + 3)
        self.assertEqual(result["wpm"], 60)

    def test_empty_typing_is_rejected(self):
        result = score_typing(MORNING["text"], "   ", 20000)
        self.assertFalse(result["valid"])
        self.assertEqual(result["wpm"], 0)
        self.assertIn("Type the passage first", result["error"])
        self.assertFalse(score_typing(MORNING["text"], None, 20000)["valid"])

    def test_too_fast_result_is_rejected(self):
        short = score_typing(MORNING["text"], MORNING["text"], MIN_TYPING_MS - 1)
        self.assertFalse(short["valid"])
        self.assertIn("less than 5 seconds", short["error"])
        # Enough time for the 5-second rule, but above the wpm limit.
        fast_ms = int(round(N * 60000 / (MAX_TYPING_WPM + 20)))
        fast = score_typing(MORNING["text"], MORNING["text"], fast_ms)
        self.assertFalse(fast["valid"])
        self.assertGreater(fast["wpm"], MAX_TYPING_WPM)
        self.assertIn(str(MAX_TYPING_WPM), fast["error"])
        # Just under the limit counts.
        ok_ms = int(round(N * 60000 / (MAX_TYPING_WPM - 1)))
        ok = score_typing(MORNING["text"], MORNING["text"], ok_ms)
        self.assertTrue(ok["valid"], ok)
        self.assertLessEqual(ok["wpm"], MAX_TYPING_WPM)

    def test_low_accuracy_is_rejected(self):
        typed = " ".join(MORNING["text"].split()[:20])
        result = score_typing(MORNING["text"], typed, N * 1000)
        self.assertFalse(result["valid"])
        self.assertLess(result["accuracy"], MIN_ACCURACY)
        self.assertIn("at least", result["error"])
        self.assertIn("60%", result["error"])

    def test_missing_tail_is_accurate_only_for_typed_words(self):
        typed = " ".join(MORNING["text"].split()[:int(N * 0.8)])
        result = score_typing(MORNING["text"], typed, N * 1000)
        self.assertTrue(result["valid"], result)  # about 79% of the words matched
        self.assertLess(result["accuracy"], 100.0)
        self.assertEqual(result["correct_words"], len(typed.split()))
        self.assertEqual(result["wpm"], int(round(len(typed.split()) * 60.0 / N)))

    def test_too_slow_typing_is_rejected_and_never_saved(self):
        # 54 correct words in 400 s is about 8 wpm: below the 10 wpm baseline floor.
        result = score_typing(MORNING["text"], MORNING["text"], 400000)
        self.assertFalse(result["valid"])
        self.assertIn(f"slower than {TYPING_WPM_MIN} wpm", result["error"])
        with self.assertRaises(ValueError) as ctx:
            build_record("morning", MORNING["text"], 400000)
        self.assertIn(f"slower than {TYPING_WPM_MIN} wpm", str(ctx.exception))

    def test_result_at_baseline_floor_survives_save_and_reload(self):
        ms = int(round(N * 60000 / TYPING_WPM_MIN))
        result = score_typing(MORNING["text"], MORNING["text"], ms)
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["wpm"], TYPING_WPM_MIN)
        record = build_record("morning", MORNING["text"], ms, taken_at=1700000000)
        self.assertEqual(normalize_speed_test(record), record)
        cfg = Config.from_dict({"typing_wpm": TYPING_WPM_MIN, "speed_test": record})
        cfg.normalize()
        self.assertEqual(cfg.typing_wpm, TYPING_WPM_MIN)
        self.assertEqual(cfg.speed_test, record)


class VoiceScoreTests(unittest.TestCase):
    def test_exact_dictation_scores_its_own_pace(self):
        result = score_voice(MORNING["text"], MORNING["text"], 20000)
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["wpm"], int(round(N * 60000 / 20000)))
        self.assertEqual(result["accuracy"], 100.0)
        self.assertEqual(result["correct_words"], N)
        self.assertEqual(result["seconds"], 20.0)

    def test_dictation_ignores_punctuation_and_counts_wrong_words(self):
        spoken = replace_word(MORNING["text"], 9).replace(".", "").lower()
        result = score_voice(MORNING["text"], spoken, 20000)
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["correct_words"], N - 1)
        self.assertEqual(result["accuracy"], round(100.0 * (N - 1) / N, 1))
        self.assertEqual(result["wpm"], int(round((N - 1) * 60000 / 20000)))

    def test_empty_or_short_recording_is_rejected(self):
        empty = score_voice(MORNING["text"], "", 5000)
        self.assertFalse(empty["valid"])
        self.assertIn("No speech", empty["error"])
        short = score_voice(MORNING["text"], MORNING["text"], MIN_VOICE_MS - 1)
        self.assertFalse(short["valid"])
        self.assertIn("too short", short["error"])

    def test_unrelated_speech_is_rejected(self):
        result = score_voice(MORNING["text"], "The quick brown fox jumps over the lazy dog.", 3000)
        self.assertFalse(result["valid"])
        self.assertLess(result["accuracy"], MIN_ACCURACY)
        self.assertIn("at least", result["error"])

    def test_impossibly_fast_dictation_is_rejected(self):
        too_fast_ms = int(round(N * 60000 / (MAX_VOICE_WPM + 50)))
        result = score_voice(MORNING["text"], MORNING["text"], too_fast_ms)
        self.assertFalse(result["valid"])
        self.assertIn(str(MAX_VOICE_WPM), result["error"])
        ok_ms = int(round(N * 60000 / (MAX_VOICE_WPM - 20)))
        self.assertTrue(score_voice(MORNING["text"], MORNING["text"], ok_ms)["valid"])

    def test_too_slow_dictation_is_rejected(self):
        slow_ms = int(round(N * 60000 / (TYPING_WPM_MIN - 3)))
        result = score_voice(MORNING["text"], MORNING["text"], slow_ms)
        self.assertFalse(result["valid"])
        self.assertLess(result["wpm"], TYPING_WPM_MIN)
        self.assertIn(f"slower than {TYPING_WPM_MIN} wpm", result["error"])


class EvaluateAndRecordTests(unittest.TestCase):
    def test_compare_typing_and_dictation(self):
        spoken = replace_word(MORNING["text"], 9)
        result = evaluate("morning", MORNING["text"], N * 1000, spoken, 20000, 400)
        typing, voice = result["typing"], result["voice"]
        self.assertTrue(typing["valid"] and voice["valid"], result)
        self.assertEqual(result["passage"], {"id": "morning", "title": "Morning in town"})
        self.assertEqual(typing["wpm"], 60)
        self.assertEqual(voice["wpm"], int(round((N - 1) * 60000 / 20000)))
        self.assertEqual(voice["insert_ms"], 400)
        self.assertEqual(result["speedup"], round(voice["wpm"] / 60.0, 2))
        self.assertEqual(result["time_saved_seconds"], round(N - 20.4, 1))

    def test_typing_only_and_invalid_rounds(self):
        only = evaluate("morning", MORNING["text"], N * 1000)
        self.assertIsNone(only["voice"])
        self.assertIsNone(only["speedup"])
        self.assertIsNone(only["time_saved_seconds"])
        # A failed typing round means no comparison, even with good speech.
        bad_typing = evaluate("morning", "nope nope", 20000, MORNING["text"], 20000, 300)
        self.assertFalse(bad_typing["typing"]["valid"])
        self.assertTrue(bad_typing["voice"]["valid"])
        self.assertIsNone(bad_typing["speedup"])
        self.assertIsNone(bad_typing["time_saved_seconds"])
        # A failed dictation round keeps the typing result and explains why.
        bad_voice = evaluate("morning", MORNING["text"], N * 1000, "only a few words", 2000, 300)
        self.assertTrue(bad_voice["typing"]["valid"])
        self.assertFalse(bad_voice["voice"]["valid"])
        self.assertTrue(bad_voice["voice"]["error"])
        self.assertIsNone(bad_voice["speedup"])
        with self.assertRaises(ValueError):
            evaluate("missing", MORNING["text"], N * 1000)

    def test_slow_dictation_saves_no_time(self):
        # Typing in 20 s, but dictation takes 30 s plus insert time.
        result = evaluate("morning", MORNING["text"], 20000, MORNING["text"], 30000, 500)
        self.assertEqual(result["time_saved_seconds"], 0.0)
        self.assertLess(result["speedup"], 1.0)

    def test_build_record_with_voice_roundtrips_normalization(self):
        spoken = replace_word(MORNING["text"], 9)
        record = build_record("morning", MORNING["text"], N * 1000, spoken, 20000, 400,
                              taken_at=1700000000, attempt=3)
        self.assertEqual(record["taken_at"], 1700000000)
        self.assertEqual(record["passage_id"], "morning")
        self.assertEqual(record["attempt"], 3)
        self.assertEqual(record["typing"], {
            "wpm": 60, "accuracy": 100.0, "ms": N * 1000,
            "correct_words": N, "total_words": N, "words": N,
        })
        self.assertEqual(record["voice"]["wpm"], int(round((N - 1) * 60000 / 20000)))
        self.assertEqual(record["voice"]["insert_ms"], 400)
        self.assertEqual(record["speedup"], round(record["voice"]["wpm"] / 60.0, 2))
        self.assertEqual(record["time_saved_seconds"], round(N - 20.4, 1))
        self.assertEqual(normalize_speed_test(record), record)
        self.assertEqual(normalize_speed_test(json.loads(json.dumps(record))), record)

    def test_build_record_typing_only_and_errors(self):
        record = build_record("team", " ".join(get_passage("team")["text"].split()), 60000, taken_at=50)
        self.assertIsNone(record["voice"])
        self.assertIsNone(record["speedup"])
        self.assertIsNone(record["time_saved_seconds"])
        self.assertEqual(record["attempt"], 1)
        self.assertEqual(record["taken_at"], 50)
        self.assertEqual(normalize_speed_test(record), record)
        with self.assertRaises(ValueError) as ctx:
            build_record("morning", MORNING["text"], 2000)
        self.assertIn("less than 5 seconds", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            build_record("morning", MORNING["text"], N * 1000, "two words only", 2000)
        self.assertIn("at least", str(ctx.exception))
        with self.assertRaises(ValueError):
            build_record("missing", MORNING["text"], N * 1000)

    def test_record_values_are_clamped(self):
        record = build_record("morning", MORNING["text"], N * 1000, taken_at=-20, attempt=0)
        self.assertEqual(record["taken_at"], 0)
        self.assertEqual(record["attempt"], 1)


class NormalizeSpeedTestTests(unittest.TestCase):
    def setUp(self):
        self.record = build_record("morning", MORNING["text"], N * 1000, MORNING["text"], 20000, 350,
                                   taken_at=1700000000, attempt=2)

    def test_junk_values_return_empty(self):
        for value in (None, "text", [], {}, {"passage_id": "nope"},
                      {"passage_id": "morning"},
                      {"passage_id": "morning", "typing": "bad"},
                      {"passage_id": "morning", "typing": {"wpm": 5, "ms": 20000, "total_words": N}},
                      {"passage_id": "morning", "typing": {"wpm": 999, "ms": 20000, "total_words": N}},
                      {"passage_id": "morning", "typing": {"wpm": 60, "ms": 0, "total_words": N}},
                      {"passage_id": "morning", "typing": {"wpm": 60, "ms": 20000, "total_words": 0}}):
            self.assertEqual(normalize_speed_test(value), {}, value)

    def test_stored_comparison_is_recomputed_and_bad_voice_dropped(self):
        raw = json.loads(json.dumps(self.record))
        raw["speedup"] = 99.0
        raw["time_saved_seconds"] = 999.0
        raw["voice"]["accuracy"] = 150
        fixed = normalize_speed_test(raw)
        self.assertEqual(fixed["typing"], self.record["typing"])
        self.assertEqual(fixed["voice"]["accuracy"], 100.0)
        self.assertEqual(fixed["voice"]["ms"], self.record["voice"]["ms"])
        self.assertEqual(fixed["speedup"], self.record["speedup"])
        self.assertEqual(fixed["time_saved_seconds"], self.record["time_saved_seconds"])
        # A speaking time of zero or less makes the voice result invalid;
        # an out-of-range pace is dropped too. The typing result stays.
        for patch in ({"ms": -5}, {"ms": 0}, {"wpm": 5}, {"wpm": 999}):
            raw = json.loads(json.dumps(self.record))
            raw["voice"].update(patch)
            fixed = normalize_speed_test(raw)
            self.assertIsNone(fixed["voice"], patch)
            self.assertIsNone(fixed["speedup"], patch)
            self.assertIsNone(fixed["time_saved_seconds"], patch)
            self.assertEqual(fixed["typing"], self.record["typing"], patch)

    def test_strings_and_unknown_keys_are_cleaned(self):
        raw = json.loads(json.dumps(self.record))
        raw["junk"] = True
        raw["typing"]["wpm"] = "60"
        raw["typing"]["accuracy"] = "100.04"
        raw["taken_at"] = "1700000000"
        raw["voice"]["extra"] = 1
        fixed = normalize_speed_test(raw)
        self.assertEqual(fixed, self.record)
        self.assertNotIn("junk", fixed)
        self.assertNotIn("extra", fixed["voice"])


class ProfileAndConfigTests(unittest.TestCase):
    def test_profile_defaults_and_normalize(self):
        self.assertEqual(Config().profile, {"name": "", "use_case": "mixed", "typing_level": "unsure", "updated_at": 0})
        self.assertEqual(normalize_profile(None), Config().profile)
        self.assertEqual(normalize_profile("junk"), Config().profile)
        cleaned = normalize_profile({"name": "  Sam   Lee " + "x" * 80, "use_case": "CODE",
                                     "typing_level": "FAST", "updated_at": "123"})
        self.assertTrue(cleaned["name"].startswith("Sam Lee"))
        self.assertEqual(len(cleaned["name"]), 40)
        self.assertEqual(cleaned["use_case"], "code")
        self.assertEqual(cleaned["typing_level"], "fast")
        self.assertEqual(cleaned["updated_at"], 123)
        odd = normalize_profile({"name": 7, "use_case": "poetry", "typing_level": "warp", "updated_at": "bad"})
        self.assertEqual(odd, {"name": "7", "use_case": "mixed", "typing_level": "unsure", "updated_at": 0})

    def test_config_roundtrip_with_profile_and_speed_test(self):
        record = build_record("team", get_passage("team")["text"], 60000, get_passage("team")["text"],
                              20000, 350, taken_at=1700000000, attempt=2)
        cfg = Config(
            onboarding_done=True,
            profile={"name": "Sam", "use_case": "code", "typing_level": "fast", "updated_at": 55},
            speed_test=record,
            typing_wpm=record["typing"]["wpm"],
        )
        loaded = Config.from_dict(cfg.to_dict())
        self.assertEqual(loaded.profile["name"], "Sam")
        self.assertEqual(loaded.profile["use_case"], "code")
        self.assertEqual(loaded.profile["typing_level"], "fast")
        self.assertEqual(loaded.speed_test, record)
        self.assertEqual(loaded.typing_wpm, record["typing"]["wpm"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg.save(path)
            again = load_config(path)
            self.assertEqual(again.speed_test, record)
            self.assertEqual(again.profile, loaded.profile)
            self.assertEqual(again.typing_wpm, loaded.typing_wpm)

    def test_typing_wpm_is_clamped(self):
        self.assertEqual(Config().typing_wpm, 0)
        self.assertEqual(Config.from_dict({"typing_wpm": 47}).typing_wpm, 47)
        self.assertEqual(Config.from_dict({"typing_wpm": 10}).typing_wpm, 10)
        self.assertEqual(Config.from_dict({"typing_wpm": 250}).typing_wpm, 250)
        self.assertEqual(Config.from_dict({"typing_wpm": 9}).typing_wpm, 0)
        self.assertEqual(Config.from_dict({"typing_wpm": 251}).typing_wpm, 0)
        self.assertEqual(Config.from_dict({"typing_wpm": -30}).typing_wpm, 0)
        self.assertEqual(Config.from_dict({"typing_wpm": "50"}).typing_wpm, 50)
        cfg = Config(typing_wpm=300)
        cfg.normalize()
        self.assertEqual(cfg.typing_wpm, 0)

    def test_bad_saved_speed_test_is_dropped(self):
        self.assertEqual(Config.from_dict({"speed_test": {"passage_id": "morning", "typing": {"wpm": 5}}}).speed_test, {})
        self.assertEqual(Config.from_dict({"speed_test": "junk"}).speed_test, {})
        self.assertEqual(Config.from_dict({"profile": "junk"}).profile, Config().profile)

    def test_old_config_gets_profile_and_keeps_onboarding_migration(self):
        old = Config.from_dict({"hotkey": "ctrl+alt", "model": "base.en"})
        self.assertTrue(old.onboarding_done)
        self.assertEqual(old.typing_wpm, 0)
        self.assertEqual(old.speed_test, {})
        self.assertEqual(old.profile["name"], "")


class TypingBaselineTests(unittest.TestCase):
    def test_baseline_helper(self):
        self.assertEqual(typing_baseline(None), (40, "default"))
        self.assertEqual(typing_baseline(0), (40, "default"))
        self.assertEqual(typing_baseline(5), (40, "default"))
        self.assertEqual(typing_baseline(999), (40, "default"))
        self.assertEqual(typing_baseline("bad"), (40, "default"))
        self.assertEqual(typing_baseline(47), (47, "test"))
        self.assertEqual(typing_baseline(40), (40, "test"))

    def test_time_saved_uses_measured_typing_speed(self):
        day = date(2026, 3, 15)
        now = local_ts(day, 23)
        text = "one two three four five six seven eight nine ten"
        row = paced(local_ts(day, 9), text, 4000, 100)
        default = build_insights([row], now=now)
        pace = default["pace"]
        self.assertEqual(pace["typing_wpm"], 40)
        self.assertEqual(pace["typing_wpm_source"], "default")
        self.assertEqual(pace["typing_test_at"], 0)
        # 10 words at 40 wpm = 15 s of typing minus 4.1 s speaking and insert.
        self.assertEqual(pace["time_saved_seconds"], 10.9)

        tested = build_insights([row], now=now, typing_wpm=50, typing_test_at=1234567)
        pace = tested["pace"]
        self.assertEqual(pace["typing_wpm"], 50)
        self.assertEqual(pace["typing_wpm_source"], "test")
        self.assertEqual(pace["typing_test_at"], 1234567)
        # 10 words at 50 wpm = 12 s; 12 - 4.1 = 7.9 s.
        self.assertEqual(pace["time_saved_seconds"], 7.9)
        self.assertEqual(pace["time_saved_minutes"], 0.1)
        self.assertEqual(pace["avg_wpm"], 150)

        same_as_default = build_insights([row], now=now, typing_wpm=40, typing_test_at=77)
        self.assertEqual(same_as_default["pace"]["typing_wpm"], 40)
        self.assertEqual(same_as_default["pace"]["typing_wpm_source"], "test")
        self.assertEqual(same_as_default["pace"]["time_saved_seconds"], 10.9)

    def test_invalid_baseline_falls_back_to_default(self):
        day = date(2026, 3, 15)
        row = paced(local_ts(day, 9), "one two three four five six seven eight nine ten", 4000, 100)
        for value in (None, 0, 5, 999, "bad"):
            pace = build_insights([row], now=local_ts(day, 23), typing_wpm=value)["pace"]
            self.assertEqual(pace["typing_wpm"], 40, value)
            self.assertEqual(pace["typing_wpm_source"], "default", value)
            self.assertEqual(pace["time_saved_seconds"], 10.9, value)

    def test_legacy_history_still_reports_baseline(self):
        day = date(2026, 3, 15)
        row = {"ts": local_ts(day, 9), "text": "Legacy entry with no timing", "ok": True}
        pace = build_insights([row], now=local_ts(day, 23), typing_wpm=55, typing_test_at=9)["pace"]
        self.assertIsNone(pace["avg_wpm"])
        self.assertEqual(pace["typing_wpm"], 55)
        self.assertEqual(pace["typing_wpm_source"], "test")
        self.assertEqual(pace["time_saved_seconds"], 0.0)

    def test_slow_dictation_saves_nothing(self):
        day = date(2026, 3, 15)
        row = paced(local_ts(day, 9), "one two three four five six seven eight nine ten", 60000, 100)
        pace = build_insights([row], now=local_ts(day, 23))["pace"]
        self.assertEqual(pace["time_saved_seconds"], 0.0)


class BridgeSpeedTestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FREEFLOW_HOME")
        os.environ["FREEFLOW_HOME"] = self.tmp.name
        from freeflow.bridge import Bridge

        self.bridge = Bridge(preload=False)
        self.out = io.StringIO()
        self.bridge.set_protocol_stream(self.out)
        self.events: list[dict] = []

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
        messages = [json.loads(line) for line in self.out.getvalue().strip().splitlines()]
        self.events.extend(m for m in messages if m.get("event"))
        return messages[-1]

    def test_info_returns_passages_and_limits(self):
        res = self.request("speedtest.info")
        self.assertTrue(res["ok"], res)
        info = res["result"]
        self.assertEqual([p["id"] for p in info["passages"]], ["morning", "team", "evening"])
        self.assertEqual(info["default_typing_wpm"], 40)
        for key in ("min_typing_ms", "max_typing_wpm", "min_voice_ms", "max_voice_wpm", "min_accuracy"):
            self.assertIn(key, info["limits"])

    def test_phase_marks_the_dictation_round(self):
        res = self.request("speedtest.phase", {"phase": "dictating"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["result"]["phase"], "dictating")
        self.assertTrue(self.bridge.engine._suppress_history)
        res = self.request("speedtest.phase", {"phase": "idle"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["result"]["phase"], "idle")
        self.assertFalse(self.bridge.engine._suppress_history)

    def test_score_reports_valid_and_invalid_rounds(self):
        info = self.request("speedtest.info")["result"]
        passage = info["passages"][0]
        words = len(passage["text"].split())
        res = self.request("speedtest.score", {
            "passage_id": passage["id"], "typed_text": passage["text"], "typed_ms": words * 1000,
        })
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["result"]["typing"]["valid"])
        self.assertEqual(res["result"]["typing"]["wpm"], 60)
        self.assertEqual(res["result"]["typing"]["accuracy"], 100.0)
        self.assertIsNone(res["result"]["voice"])

        short = self.request("speedtest.score", {
            "passage_id": passage["id"], "typed_text": passage["text"], "typed_ms": 2000,
        })
        self.assertTrue(short["ok"], short)
        self.assertFalse(short["result"]["typing"]["valid"])
        self.assertTrue(short["result"]["typing"]["error"])

        bad = self.request("speedtest.score", {"passage_id": "nope", "typed_text": "x", "typed_ms": 9000})
        self.assertFalse(bad["ok"])
        self.assertIn("Unknown passage", bad["error"])

    def test_save_with_voice_updates_config_and_insights(self):
        self.bridge.history.add("one two three four five six seven eight nine ten", raw="ten words",
                                app="Notepad", latency_ms=100, ok=True, duration_ms=4000, words=10, wpm=150)
        before = self.request("insights.get")["result"]["pace"]
        self.assertEqual(before["typing_wpm"], 40)
        self.assertEqual(before["typing_wpm_source"], "default")
        self.assertEqual(before["time_saved_seconds"], 10.9)

        info = self.request("speedtest.info")["result"]
        passage = info["passages"][0]
        words = len(passage["text"].split())
        spoken = replace_word(passage["text"], 9)
        res = self.request("speedtest.save", {
            "passage_id": passage["id"], "typed_text": passage["text"], "typed_ms": words * 1000,
            "spoken_text": spoken, "spoken_ms": 20000, "insert_ms": 380,
        })
        self.assertTrue(res["ok"], res)
        record = res["result"]["speed_test"]
        self.assertEqual(record["passage_id"], passage["id"])
        self.assertEqual(record["attempt"], 1)
        self.assertEqual(record["typing"]["wpm"], 60)
        self.assertEqual(record["voice"]["wpm"], int(round((words - 1) * 60000 / 20000)))
        self.assertEqual(record["voice"]["insert_ms"], 380)
        self.assertEqual(record["speedup"], round(record["voice"]["wpm"] / 60.0, 2))
        self.assertEqual(record["time_saved_seconds"], round(words - 20.38, 1))
        self.assertEqual(self.bridge.config.typing_wpm, 60)
        self.assertEqual(self.bridge.config.speed_test, record)
        saved = json.loads((Path(self.tmp.name) / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["typing_wpm"], 60)
        self.assertEqual(saved["speed_test"]["passage_id"], passage["id"])
        self.assertTrue([e for e in self.events if e["event"] == "config"])

        after = self.request("insights.get")["result"]["pace"]
        self.assertEqual(after["typing_wpm"], 60)
        self.assertEqual(after["typing_wpm_source"], "test")
        self.assertEqual(after["typing_test_at"], record["taken_at"])
        # 10 words at 60 wpm = 10 s of typing minus 4.1 s speaking and insert.
        self.assertEqual(after["time_saved_seconds"], 5.9)

        # A second save gets the next attempt number.
        again = self.request("speedtest.save", {
            "passage_id": "team", "typed_text": get_passage("team")["text"],
            "typed_ms": 55000,
        })
        self.assertTrue(again["ok"], again)
        self.assertEqual(again["result"]["speed_test"]["attempt"], 2)
        self.assertIsNone(again["result"]["speed_test"]["voice"])
        self.assertEqual(self.bridge.config.typing_wpm, again["result"]["speed_test"]["typing"]["wpm"])

    def test_typing_only_save(self):
        passage = get_passage("evening")
        words = len(passage["text"].split())
        res = self.request("speedtest.save", {
            "passage_id": "evening", "typed_text": passage["text"], "typed_ms": words * 1000,
        })
        self.assertTrue(res["ok"], res)
        record = res["result"]["speed_test"]
        self.assertIsNone(record["voice"])
        self.assertIsNone(record["speedup"])
        self.assertIsNone(record["time_saved_seconds"])
        self.assertEqual(record["typing"]["wpm"], 60)
        self.assertEqual(self.bridge.config.typing_wpm, 60)
        pace = self.request("insights.get")["result"]["pace"]
        self.assertEqual(pace["typing_wpm"], 60)
        self.assertEqual(pace["typing_wpm_source"], "test")

    def test_invalid_save_leaves_config_unchanged(self):
        passage = get_passage("morning")
        words = len(passage["text"].split())
        bad = self.request("speedtest.save", {
            "passage_id": "morning", "typed_text": passage["text"], "typed_ms": 3000,
        })
        self.assertFalse(bad["ok"])
        self.assertIn("seconds", bad["error"])
        bad_voice = self.request("speedtest.save", {
            "passage_id": "morning", "typed_text": passage["text"], "typed_ms": words * 1000,
            "spoken_text": "two words only", "spoken_ms": 2000,
        })
        self.assertFalse(bad_voice["ok"])
        self.assertIn("at least", bad_voice["error"])
        bad_passage = self.request("speedtest.save", {
            "passage_id": "nope", "typed_text": "x", "typed_ms": 60000,
        })
        self.assertFalse(bad_passage["ok"])
        self.assertEqual(self.bridge.config.typing_wpm, 0)
        self.assertEqual(self.bridge.config.speed_test, {})
        pace = self.request("insights.get")["result"]["pace"]
        self.assertEqual(pace["typing_wpm"], 40)
        self.assertEqual(pace["typing_wpm_source"], "default")

    def test_profile_and_baseline_through_config_update(self):
        cfg = self.request("status")["result"]["config"]
        self.assertEqual(cfg["profile"]["name"], "")
        self.assertEqual(cfg["typing_wpm"], 0)
        cfg["profile"] = {"name": "  Sam   Lee ", "use_case": "CODE", "typing_level": "fast",
                          "updated_at": 123, "junk": True}
        cfg["typing_wpm"] = 52
        res = self.request("config.update", {"config": cfg})
        self.assertTrue(res["ok"], res)
        updated = res["result"]["config"]
        self.assertEqual(updated["profile"], {"name": "Sam Lee", "use_case": "code",
                                              "typing_level": "fast", "updated_at": 123})
        self.assertEqual(updated["typing_wpm"], 52)
        saved = json.loads((Path(self.tmp.name) / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["profile"]["name"], "Sam Lee")
        self.assertEqual(saved["typing_wpm"], 52)
        # Back to the default baseline.
        updated["typing_wpm"] = 0
        res = self.request("config.update", {"config": updated})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["result"]["config"]["typing_wpm"], 0)
        self.assertEqual(self.request("insights.get")["result"]["pace"]["typing_wpm"], 40)


if __name__ == "__main__":
    unittest.main()
