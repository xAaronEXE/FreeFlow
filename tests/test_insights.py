import unittest
from datetime import date, datetime, timedelta

from freeflow.insights import (
    FILLER_PHRASES,
    build_insights,
    count_phrases,
    count_words,
    tokens,
    words_per_minute,
)


def local_ts(day: date, hour: int = 12, minute: int = 0) -> int:
    return int(datetime(day.year, day.month, day.day, hour, minute).timestamp())


def entry(ts_val: int, text: str, raw: str | None = None, app: str = "Notepad",
          latency_ms: int = 100, ok: bool = True, duration_ms: int = 0,
          wpm: int | None = None, words: int | None = None) -> dict:
    item = {
        "ts": ts_val, "text": text, "raw": text if raw is None else raw,
        "app": app, "latency_ms": latency_ms, "ok": ok,
    }
    if duration_ms:
        item["duration_ms"] = duration_ms
    if wpm is not None:
        item["wpm"] = wpm
    if words is not None:
        item["words"] = words
    return item


def labels(data: dict) -> list[str]:
    return [t["label"] for t in data["profile"]["traits"]]


class HelperTests(unittest.TestCase):
    def test_count_words_matches_hub_rule(self):
        self.assertEqual(count_words("  hello   world "), 2)
        self.assertEqual(count_words(""), 0)
        self.assertEqual(count_words("one\ntwo\tthree"), 3)

    def test_words_per_minute_guard(self):
        self.assertEqual(words_per_minute(10, 4000), 150)
        self.assertEqual(words_per_minute(8, 2000), 240)
        self.assertEqual(words_per_minute(3, 1000), 180)  # smallest clip that counts
        self.assertEqual(words_per_minute(2, 2000), 0)    # too few words to tell
        self.assertEqual(words_per_minute(5, 999), 0)     # under one second
        self.assertEqual(words_per_minute(1, 300), 0)     # too short to tell
        self.assertEqual(words_per_minute(0, 5000), 0)
        self.assertEqual(words_per_minute(5, 0), 0)

    def test_phrase_counting_uses_longest_match_and_word_boundaries(self):
        counts = count_phrases("Um, you know, kind of. You know it.", FILLER_PHRASES)
        self.assertEqual(counts["you know"], 2)
        self.assertEqual(counts["kind of"], 1)
        self.assertEqual(counts["um"], 1)
        self.assertEqual(sum(counts.values()), 4)
        self.assertEqual(count_phrases("umbrella, humor, summary", FILLER_PHRASES), {})

    def test_tokens_normalize_case_and_apostrophes(self):
        self.assertEqual(tokens("I’m sure it’s fine"), ["i'm", "sure", "it's", "fine"])
        self.assertEqual(tokens("follow-up email"), ["follow", "up", "email"])


class PaceTests(unittest.TestCase):
    def setUp(self):
        self.now_day = date(2026, 3, 15)
        self.now = local_ts(self.now_day, 23)

    def test_empty_history(self):
        data = build_insights([], now=self.now)
        self.assertFalse(data["has_data"])
        self.assertEqual(data["totals"]["dictations"], 0)
        self.assertIsNone(data["pace"]["avg_wpm"])
        self.assertEqual(data["pace"]["sessions_timed"], 0)
        self.assertEqual(data["pace"]["wpm_history"], [])
        self.assertEqual(len(data["activity"]["daily"]), 14)
        self.assertTrue(all(d["words"] == 0 for d in data["activity"]["daily"]))
        self.assertEqual(data["activity"]["top_apps"], [])
        self.assertEqual(data["profile"]["traits"], [])
        self.assertEqual(data["profile"]["summary"], "")

    def test_legacy_entries_have_no_pace_but_keep_profile(self):
        day = self.now_day
        entries = [
            entry(local_ts(day - timedelta(days=1), 9), "Please send the notes to the team today."),
            entry(local_ts(day - timedelta(days=2), 10), "The release build passed all checks."),
        ]
        data = build_insights(entries, now=self.now)
        self.assertTrue(data["has_data"])
        self.assertEqual(data["totals"]["dictations"], 2)
        self.assertEqual(data["totals"]["words"], 14)
        self.assertIsNone(data["pace"]["avg_wpm"])
        self.assertIsNone(data["pace"]["best_wpm"])
        self.assertEqual(data["pace"]["sessions_timed"], 0)
        self.assertEqual(data["pace"]["untimed"], 2)
        self.assertTrue(data["profile"]["summary"].startswith("You dictate"))
        words = [w["word"] for w in data["profile"]["top_words"]]
        self.assertIn("notes", words)
        self.assertNotIn("the", words)
        self.assertNotIn("please", words)  # polite word, not a content word

    def test_pace_metrics_from_timed_sessions(self):
        day = self.now_day
        entries = [
            # 10 words in 4 s = 150 wpm (computed, no stored wpm)
            entry(local_ts(day, 9), "We should send the release notes to the team today.",
                  app="Slack", latency_ms=100, duration_ms=4000),
            # 6 words in 3 s = 120 wpm
            entry(local_ts(day, 10), "Book the room for Friday please.",
                  app="Outlook", latency_ms=250, duration_ms=3000),
            # 15 words in 4 s = 225 wpm
            entry(local_ts(day, 11), "Make sure the follow up email goes out before the end of the day today.",
                  app="Slack", latency_ms=150, duration_ms=4000),
            # 5 words in 2.5 s = 120 wpm
            entry(local_ts(day, 12), "Thanks for the quick update.",
                  app="Slack", latency_ms=300, duration_ms=2500),
            # Legacy entry without timing
            entry(local_ts(day, 13), "This one has no timing information at all."),
            # Too short to count for pace
            entry(local_ts(day, 14), "Yes.", duration_ms=600, wpm=100),
            # Failed insert is not counted for pace
            entry(local_ts(day, 15), "This insert did not land in the app.", duration_ms=3000, ok=False),
        ]
        data = build_insights(entries, now=self.now)
        pace = data["pace"]
        self.assertEqual(pace["sessions_timed"], 4)
        self.assertEqual(data["totals"]["dictations"], 7)
        self.assertEqual(data["totals"]["failed"], 1)
        self.assertEqual(pace["untimed"], 3)
        # 36 words in 13.5 s -> 160 wpm overall.
        self.assertEqual(pace["avg_wpm"], 160)
        self.assertEqual(pace["median_wpm"], 135)   # middle of 120, 120, 150, 225
        self.assertEqual(pace["best_wpm"], 225)
        self.assertEqual(pace["last_wpm"], 120)
        self.assertEqual(pace["avg_duration_sec"], 3.4)
        self.assertEqual(pace["avg_words_per_dictation"], 9.0)
        self.assertEqual(pace["speaking_seconds"], 13.5)
        self.assertEqual(pace["typing_wpm"], 40)
        # Typing 36 words at 40 wpm takes 54 s; speaking + insert takes 14.3 s.
        self.assertEqual(pace["time_saved_seconds"], 39.7)
        self.assertEqual(pace["time_saved_minutes"], 0.7)
        self.assertEqual([h["wpm"] for h in pace["wpm_history"]], [150, 120, 225, 120])
        self.assertEqual(pace["wpm_history"][-1]["app"], "Slack")

    def test_stored_wpm_wins_over_recomputed(self):
        day = self.now_day
        entries = [entry(local_ts(day, 9), "One two three four five six seven eight",
                         duration_ms=3000, wpm=188, words=8)]
        data = build_insights(entries, now=self.now)
        # The saved pace is shown per session and as the best; the overall average
        # still comes from total words over total speaking time.
        self.assertEqual(data["pace"]["wpm_history"][0]["wpm"], 188)
        self.assertEqual(data["pace"]["best_wpm"], 188)
        self.assertEqual(data["pace"]["last_wpm"], 188)
        self.assertEqual(data["pace"]["avg_wpm"], 160)

    def test_wpm_history_is_capped_at_twenty_recent_sessions(self):
        day = self.now_day
        entries = []
        for i in range(25):
            entries.append(entry(
                local_ts(day - timedelta(days=i), 9),
                f"Session number {i} has five words",
                duration_ms=3000,
            ))
        data = build_insights(entries, now=self.now)
        history = data["pace"]["wpm_history"]
        self.assertEqual(len(history), 20)
        self.assertEqual(data["pace"]["sessions_timed"], 25)
        # Entries are oldest-first, so the newest timed session comes last.
        self.assertGreater(history[-1]["ts"], history[0]["ts"])

    def test_pace_traits_thresholds(self):
        day = self.now_day
        # 16 words: 5 s = 192 wpm, 6.4 s = 150 wpm, 8 s = 120 wpm, 12 s = 80 wpm.
        text = "The team will review the release notes and send the final update to everyone tomorrow morning."
        self.assertEqual(count_words(text), 16)
        cases = [
            (5.0, "Fast talker", "at a fast pace"),
            (6.4, "Quick pace", "at a quick pace"),
            (8.0, "Steady pace", "at a steady pace"),
            (12.0, "Unhurried pace", "at an unhurried pace"),
        ]
        for seconds, expected, pace_words in cases:
            duration_ms = int(seconds * 1000)
            wpm = round(16 * 60000 / duration_ms)
            data = build_insights([entry(local_ts(day, 9), text, duration_ms=duration_ms)], now=self.now)
            self.assertIn(expected, labels(data), (seconds, wpm, labels(data)))
            pace_trait = data["profile"]["traits"][0]
            self.assertEqual(pace_trait["detail"], f"You average {wpm} words per minute.")
            self.assertIn(pace_words, data["profile"]["summary"], (seconds, wpm, data["profile"]["summary"]))


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 3, 15)
        self.now = local_ts(self.today, 23)

    def test_daily_streak_peak_and_top_apps(self):
        d = self.today
        entries = [
            entry(local_ts(d, 9), "Make sure the release notes are ready today", app="Slack"),
            entry(local_ts(d, 14), "Send the invoice to finance", app="Slack"),
            entry(local_ts(d - timedelta(days=1), 10), "Book a table for four people", app="Notepad"),
            entry(local_ts(d - timedelta(days=2), 20), "Call Priya tomorrow morning", app="Notepad"),
            entry(local_ts(d - timedelta(days=4), 21), "The build passed and we can ship it", app="Chrome"),
            entry(local_ts(d - timedelta(days=10), 11), "Check dashboard", app="Chrome"),
        ]
        data = build_insights(entries, now=self.now)
        activity = data["activity"]
        self.assertEqual(activity["days"], 14)
        self.assertEqual(len(activity["daily"]), 14)
        self.assertEqual(activity["daily"][-1]["date"], d.isoformat())
        self.assertEqual(activity["daily"][-1]["words"], 13)  # 6 + 4 words today
        self.assertEqual(activity["daily"][-2]["date"], (d - timedelta(days=1)).isoformat())
        self.assertEqual(activity["daily"][-5]["date"], (d - timedelta(days=4)).isoformat())
        self.assertEqual(activity["daily"][0]["date"], (d - timedelta(days=13)).isoformat())
        # Today, yesterday, and 2 days ago are a 3-day streak. Day 3 is empty.
        self.assertEqual(activity["streak_days"], 3)
        self.assertEqual(activity["longest_streak"], 3)
        self.assertEqual(activity["active_days"], 5)
        self.assertEqual(activity["best_day"]["date"], d.isoformat())
        self.assertEqual(activity["best_day"]["words"], 13)
        self.assertEqual(activity["peak_hour"], 9)  # 8 words at 9:00 beats the rest
        self.assertEqual(activity["peak_period"], "morning")
        self.assertEqual(len(activity["by_hour"]), 24)
        self.assertEqual(activity["by_hour"][9], 8)
        self.assertEqual(activity["top_apps"][0]["app"], "Slack")
        self.assertEqual(activity["top_apps"][0]["dictations"], 2)
        self.assertEqual(activity["top_apps"][0]["words"], 13)
        self.assertAlmostEqual(sum(a["share"] for a in activity["top_apps"]), 100.0, delta=0.5)

    def test_streak_uses_yesterday_when_today_has_no_dictation(self):
        d = self.today
        entries = [
            entry(local_ts(d - timedelta(days=1), 9), "First day of the streak"),
            entry(local_ts(d - timedelta(days=2), 9), "Second day of the streak"),
        ]
        data = build_insights(entries, now=self.now)
        self.assertEqual(data["activity"]["streak_days"], 2)
        self.assertEqual(data["activity"]["longest_streak"], 2)

    def test_streak_is_zero_after_a_gap(self):
        d = self.today
        entries = [
            entry(local_ts(d - timedelta(days=3), 9), "Old dictation one"),
            entry(local_ts(d - timedelta(days=4), 9), "Old dictation two"),
        ]
        data = build_insights(entries, now=self.now)
        self.assertEqual(data["activity"]["streak_days"], 0)
        self.assertEqual(data["activity"]["longest_streak"], 2)

    def test_unknown_app_is_grouped(self):
        d = self.today
        entries = [entry(local_ts(d, 9), "No app name here", app="")]
        data = build_insights(entries, now=self.now)
        self.assertEqual(data["activity"]["top_apps"][0]["app"], "Unknown app")


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 3, 15)
        self.now = local_ts(self.day, 23)

    def sample_entries(self) -> list[dict]:
        d = self.day
        return [
            entry(
                local_ts(d, 9),
                "So I think we should make sure the meeting notes are ready. Can you send them to Priya, please?",
                raw="um so I think, you know, we should kind of make sure the meeting notes are ready. "
                    "Can you send them to Priya, please?",
                app="Slack",
            ),
            entry(
                local_ts(d, 10),
                "Can you please send the notes today? Thank you!",
                raw="can you please send the notes today? thank you!",
                app="Outlook",
            ),
            entry(
                local_ts(d, 11),
                "I think we need to follow up with the team tomorrow.",
                app="Slack",
            ),
            entry(
                local_ts(d, 12),
                "Make sure the follow up email goes out on Friday.",
                app="Outlook",
            ),
            entry(
                local_ts(d, 13),
                "I want to make sure the release notes are ready.",
                app="Notepad",
            ),
        ]

    def test_profile_uses_raw_for_fillers_and_clean_text_for_words(self):
        data = build_insights(self.sample_entries(), now=self.now)
        profile = data["profile"]
        self.assertTrue(profile["has_raw"])
        fillers = {f["word"]: f["count"] for f in profile["fillers"]}
        self.assertEqual(fillers["um"], 1)
        self.assertEqual(fillers["you know"], 1)
        self.assertEqual(fillers["kind of"], 1)
        self.assertGreaterEqual(profile["filler_rate"], 4.0)
        # Fillers stay out of the top words (top words come from cleaned text).
        top = [w["word"] for w in profile["top_words"]]
        self.assertNotIn("um", top)
        self.assertIn("notes", top)
        self.assertNotIn("the", top)
        # "make" and "notes" each appear 3 times in the cleaned text.
        self.assertEqual(top[:2], ["make", "notes"])
        self.assertEqual(profile["top_words"][1]["count"], 3)
        # Polite words and questions are detected.
        self.assertGreater(profile["polite_rate"], 0)
        self.assertGreater(profile["question_rate"], 0)
        self.assertEqual(profile["sentences"], 7)
        self.assertIsNotNone(profile["avg_sentence_words"])
        self.assertGreater(profile["unique_words"], 10)
        self.assertGreater(profile["vocabulary_richness"], 0)
        self.assertGreater(profile["avg_word_length"], 2)

    def test_traits_and_summary_are_generated(self):
        data = build_insights(self.sample_entries(), now=self.now)
        traits = data["profile"]["traits"]
        names = labels(data)
        self.assertIn("Thinking out loud", names)
        self.assertIn("Question asker", names)
        self.assertLessEqual(len(traits), 4)
        for trait in traits:
            self.assertTrue(trait["label"])
            self.assertTrue(trait["detail"])
        summary = data["profile"]["summary"]
        self.assertTrue(summary.startswith("You dictate"))
        self.assertIn("questions", summary)
        # No timed entry yet, so no pace trait or pace sentence.
        self.assertNotIn("Quick pace", names)
        self.assertNotIn("words per minute", summary)

    def test_repeated_phrases_skip_fillers_and_common_pairs(self):
        data = build_insights(self.sample_entries(), now=self.now)
        phrases = {p["phrase"]: p["count"] for p in data["profile"]["repeated_phrases"]}
        self.assertGreaterEqual(phrases.get("follow up", 0), 2)
        self.assertGreaterEqual(phrases.get("make sure", 0), 2)
        self.assertNotIn("you know", phrases)
        self.assertNotIn("kind of", phrases)
        self.assertNotIn("to the", phrases)
        self.assertNotIn("send the", phrases)
        self.assertNotIn("the notes", phrases)
        self.assertTrue(all(count >= 2 for count in phrases.values()))

    def test_team_player_and_vocabulary(self):
        text = ("We should update the dashboard. We need the dashboard for the team. "
                "We can send the update today to everyone.")
        data = build_insights([entry(local_ts(self.day, 9), text)], now=self.now)
        profile = data["profile"]
        self.assertGreater(profile["pronoun_we_rate"], profile["pronoun_i_rate"])
        self.assertEqual(profile["pronoun_i_rate"], 0)
        self.assertIn("Team player", labels(data))
        self.assertEqual(profile["top_words"][0], {"word": "dashboard", "count": 2})

    def test_personal_voice_trait(self):
        text = ("I think I will finish my report today. I need my notes and I can send my draft to you. "
                "I am ready to share my plan with the team and I want your feedback on my work.")
        data = build_insights([entry(local_ts(self.day, 9), text), entry(local_ts(self.day, 10), text)], now=self.now)
        self.assertIn("Personal voice", labels(data))

    def test_small_history_asks_for_more_words(self):
        data = build_insights([entry(local_ts(self.day, 9), "Hello there team.")], now=self.now)
        self.assertIn("Speak a little more", data["profile"]["summary"])
        self.assertTrue(data["has_data"])

    def test_malformed_entries_do_not_crash(self):
        entries = [
            "not a dict",
            {"ts": "bad", "text": None},
            {"text": "   "},
            entry(local_ts(self.day, 9), "A real dictation with some words"),
        ]
        data = build_insights(entries, now=self.now)
        self.assertEqual(data["totals"]["dictations"], 1)
        self.assertTrue(data["has_data"])


if __name__ == "__main__":
    unittest.main()
