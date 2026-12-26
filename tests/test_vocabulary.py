import unittest
from datetime import datetime

from freeflow.insights import (
    FILLER_TIPS,
    VOCABULARY_WORDS,
    WORD_UPGRADES,
    build_insights,
)


def entry(ts_val: int, text: str, raw: str | None = None) -> dict:
    return {
        "ts": ts_val, "text": text, "raw": text if raw is None else raw,
        "app": "Notepad", "latency_ms": 100, "ok": True,
    }


class VocabularyTests(unittest.TestCase):
    def setUp(self):
        self.now = int(datetime(2026, 5, 20, 12, 0).timestamp())

    def test_three_words_with_meaning_and_example(self):
        data = build_insights([], now=self.now)
        vocab = data["vocabulary"]
        self.assertEqual(len(vocab["words"]), 3)
        self.assertEqual(vocab["available"], len(VOCABULARY_WORDS))
        for item in vocab["words"]:
            self.assertTrue(item["word"] and item["meaning"] and item["example"])
        # The same day gives the same words.
        again = build_insights([], now=self.now + 3600)["vocabulary"]["words"]
        self.assertEqual([w["word"] for w in vocab["words"]], [w["word"] for w in again])
        # A new day rotates the list.
        next_day = build_insights([], now=self.now + 86400)["vocabulary"]["words"]
        self.assertNotEqual([w["word"] for w in vocab["words"]], [w["word"] for w in next_day])

    def test_dictionary_words_and_used_words_are_skipped(self):
        picked = [w["word"] for w in build_insights([], now=self.now)["vocabulary"]["words"]]
        dictionary = {picked[0]: picked[0]}
        used_text = f"We use {picked[1]} today."
        data = build_insights([entry(self.now - 60, used_text)], now=self.now, dictionary=dictionary)
        words = [w["word"].lower() for w in data["vocabulary"]["words"]]
        self.assertEqual(len(words), 3)
        self.assertNotIn(picked[0].lower(), words)
        self.assertNotIn(picked[1].lower(), words)
        self.assertEqual(len(set(words)), 3)

    def test_all_dictionary_values_are_skipped(self):
        picked = [w["word"] for w in build_insights([], now=self.now)["vocabulary"]["words"]]
        data = build_insights([], now=self.now, dictionary={"some phrase": picked[0]})
        words = [w["word"].lower() for w in data["vocabulary"]["words"]]
        self.assertEqual(len(words), 3)
        self.assertNotIn(picked[0].lower(), words)

    def test_word_upgrades_need_a_repeated_common_word(self):
        entries = [
            entry(self.now - 300, "This is a good plan and a good start."),
            entry(self.now - 200, "Good work. We make the plan and we make the list."),
            entry(self.now - 100, "I got a great result."),
        ]
        data = build_insights(entries, now=self.now)
        by_word = {u["word"]: u for u in data["vocabulary"]["upgrades"]}
        self.assertIn("good", by_word)
        self.assertEqual(by_word["good"]["count"], 3)
        self.assertEqual(by_word["good"]["alternatives"], list(WORD_UPGRADES["good"]))
        self.assertIn("Instead of “good” (3×)", by_word["good"]["tip"])
        self.assertIn("try “effective” or “strong”", by_word["good"]["tip"])
        # "make" appears twice, so it counts.
        self.assertIn("make", by_word)
        self.assertEqual(by_word["make"]["count"], 2)
        # "great" appears once, so it is not suggested.
        self.assertNotIn("great", by_word)

    def test_word_upgrades_are_capped_at_four(self):
        text = "good bad big small fast make help show problem idea plan think"
        entries = [entry(self.now - 200, text), entry(self.now - 100, text)]
        data = build_insights(entries, now=self.now)
        upgrades = data["vocabulary"]["upgrades"]
        self.assertEqual(len(upgrades), 4)
        for item in upgrades:
            self.assertIn(item["word"], WORD_UPGRADES)
            self.assertGreaterEqual(item["count"], 2)

    def test_filler_tips_match_the_profile_fillers(self):
        entries = [
            entry(self.now - 300, "The plan is ready.", raw="Basically, um, the plan is ready."),
            entry(self.now - 200, "We can start now.", raw="Basically, um, you know, we can start now."),
            entry(self.now - 100, "It is ready.", raw="Actually it is ready."),
        ]
        data = build_insights(entries, now=self.now)
        fills = data["profile"]["fillers"]
        self.assertTrue(any(f["word"] == "basically" and f["count"] == 2 for f in fills))
        tips = data["vocabulary"]["filler_tips"]
        by_filler = {t["filler"]: t for t in tips}
        self.assertIn("basically", by_filler)
        self.assertEqual(by_filler["basically"]["count"], 2)
        self.assertEqual(by_filler["basically"]["tip"], FILLER_TIPS["basically"])
        self.assertIn("“basically” (2×)", by_filler["basically"]["line"])
        self.assertTrue(all(t["filler"] in FILLER_TIPS for t in tips))
        self.assertLessEqual(len(tips), 4)

    def test_no_upgrades_or_filler_tips_without_repeats(self):
        data = build_insights([entry(self.now - 30, "Please send the notes today.")], now=self.now)
        self.assertEqual(data["vocabulary"]["upgrades"], [])
        self.assertEqual(data["vocabulary"]["filler_tips"], [])


if __name__ == "__main__":
    unittest.main()
