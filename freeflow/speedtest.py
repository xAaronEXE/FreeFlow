"""Fair speed test: type one passage, then dictate the same passage.

Both rounds use the same words and the same scoring rule:

- Words are separated by whitespace, the same rule FreeFlow uses elsewhere.
- A word is correct when it matches the passage at the same position,
  ignoring capital letters and punctuation.
- Net speed (wpm) = correct words per minute.
  Accuracy = correct words / words in the passage.
- Round 1 (typing) runs from the first key to the last key. The passage stays
  visible, so this round is copy-typing and favors typing. Paste is blocked,
  the box has no spellcheck, and a result below MIN_TYPING_MS or above
  MAX_TYPING_WPM does not count.
- Round 2 (dictation) uses FreeFlow's real pipeline. Its time is the speaking
  time from the hotkey press to the release, the same rule as pace. Insert
  time is reported separately and added to dictation time for "time saved".

An attempt needs at least MIN_ACCURACY percent of the words correct to count.
The typing result can replace the default 40 wpm typing baseline that Insights
uses for "Time saved". All of this stays on this PC.
"""

from __future__ import annotations

import re
import time
from typing import Any

# Passages are plain English with simple punctuation and no digits. They avoid
# spoken edit commands ("period", "comma", "new line") so cleanup does not
# change them in the dictation round. All three have about the same length.
PASSAGES: tuple[dict[str, str], ...] = (
    {
        "id": "morning",
        "title": "Morning in town",
        "text": (
            "Early in the morning, the small town wakes up slowly. A baker opens the shop "
            "and turns on the lights. Children walk to school with their bags on their backs. "
            "On the corner, a bus stops to pick up a few people. The day begins with quiet "
            "steps and the smell of fresh bread."
        ),
    },
    {
        "id": "team",
        "title": "The team plan",
        "text": (
            "The team meets on Monday to plan the week ahead. Each person shares one goal "
            "and one problem. The manager writes the notes on the board so everyone can see "
            "them. After a short talk, they agree on three small steps. By the end of the "
            "day, the plan is clear and ready to start."
        ),
    },
    {
        "id": "evening",
        "title": "Evening by the river",
        "text": (
            "After lunch, the sun moves behind a cloud and the air feels cool. Two friends "
            "sit on a bench near the river and watch the boats go by. They talk about their "
            "plans for the summer and laugh at old stories. When the light turns gold, they "
            "walk home along the quiet road."
        ),
    },
)
PASSAGE_IDS: tuple[str, ...] = tuple(p["id"] for p in PASSAGES)

# Fairness limits.
MIN_TYPING_MS = 5000       # typing faster than the whole passage in 5 s is not real typing
MAX_TYPING_WPM = 250       # above this a copy-typed result is not believable
MIN_VOICE_MS = 1000        # same minimum speaking time as pace
MAX_VOICE_WPM = 350        # above this the clip is too short or the timing is wrong
MIN_ACCURACY = 60.0        # at least this share of the passage words must match

# Valid range for the typing baseline stored in the config.
TYPING_WPM_MIN = 10
TYPING_WPM_MAX = 250

# Same word rule as insights.tokens(): letters/digits with inner apostrophes,
# lowercased, curly apostrophes made straight. Punctuation and case are ignored.
_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


def get_passage(passage_id: str) -> dict[str, str] | None:
    """Return one passage by id, or None."""
    key = str(passage_id or "").strip()
    for passage in PASSAGES:
        if passage["id"] == key:
            return passage
    return None


def next_passage_id(last_id: str = "") -> str:
    """Return the passage after the last one used, so a retake is a fresh text."""
    key = str(last_id or "").strip()
    if key in PASSAGE_IDS:
        return PASSAGE_IDS[(PASSAGE_IDS.index(key) + 1) % len(PASSAGE_IDS)]
    return PASSAGE_IDS[0]


def words_for_scoring(text: str) -> list[str]:
    """Lowercase word tokens used for scoring. Capitals and punctuation do not count."""
    cleaned = str(text or "").replace("’", "'").lower()
    return [m.group(0) for m in _WORD_RE.finditer(cleaned)]


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def _norm_int(value: Any, low: int, high: int, default: int = 0) -> int:
    return max(low, min(high, _as_int(value, default)))


def _norm_accuracy(value: Any) -> float:
    try:
        accuracy = float(value)
    except (TypeError, ValueError):
        accuracy = 0.0
    if accuracy != accuracy:  # NaN
        accuracy = 0.0
    return round(max(0.0, min(100.0, accuracy)), 1)


def _net_wpm(correct_words: int, ms: int) -> int:
    if ms <= 0 or correct_words <= 0:
        return 0
    return int(round(correct_words * 60000.0 / ms))


def compare_words(passage_text: str, attempt_text: str) -> dict[str, Any]:
    """Compare an attempt with the passage word by word, in order."""
    target = words_for_scoring(passage_text)
    attempt = words_for_scoring(attempt_text)
    total = len(target)
    correct = sum(1 for want, got in zip(target, attempt) if want == got)
    return {
        "correct_words": correct,
        "total_words": total,
        "words": len(attempt),
        "accuracy": round(100.0 * correct / total, 1) if total else 0.0,
    }


def score_typing(passage_text: str, typed_text: str, elapsed_ms: Any) -> dict[str, Any]:
    """Score the typed round. Net wpm = correct words per minute."""
    match = compare_words(passage_text, typed_text)
    ms = max(0, _as_int(elapsed_ms))
    result: dict[str, Any] = {
        **match,
        "ms": ms,
        "seconds": round(ms / 1000.0, 1),
        "wpm": 0,
        "valid": False,
        "error": "",
    }
    if not match["words"]:
        result["error"] = "Type the passage first."
        return result
    if ms < MIN_TYPING_MS:
        result["error"] = (
            f"That took less than {MIN_TYPING_MS // 1000} seconds, which is too fast to count. "
            "Paste is off for this test, so please type the passage."
        )
        return result
    wpm = _net_wpm(match["correct_words"], ms)
    result["wpm"] = wpm
    if wpm > MAX_TYPING_WPM:
        result["error"] = (
            f"That is faster than {MAX_TYPING_WPM} wpm and does not count. "
            "Paste is off for this test, so please type the passage."
        )
        return result
    if match["accuracy"] < MIN_ACCURACY:
        result["error"] = (
            f"Only {match['accuracy']}% of the words matched. You need at least "
            f"{int(MIN_ACCURACY)}% for a fair result. Fix the text and finish again."
        )
        return result
    if wpm < TYPING_WPM_MIN:
        # Below the baseline floor, so this result could not be saved.
        result["error"] = (
            f"That is slower than {TYPING_WPM_MIN} wpm, which is too slow to count as your typing speed. "
            "Try again when you can type steadily."
        )
        return result
    result["valid"] = True
    return result


def score_voice(passage_text: str, spoken_text: str, duration_ms: Any) -> dict[str, Any]:
    """Score the dictation round. Time is speaking time (press to release)."""
    match = compare_words(passage_text, spoken_text)
    ms = max(0, _as_int(duration_ms))
    result: dict[str, Any] = {
        **match,
        "ms": ms,
        "seconds": round(ms / 1000.0, 1),
        "wpm": 0,
        "valid": False,
        "error": "",
    }
    if not match["words"]:
        result["error"] = "No speech text was captured. Try the dictation round again."
        return result
    if ms < MIN_VOICE_MS:
        result["error"] = "The recording was too short to count. Hold the keys and read the whole passage."
        return result
    wpm = _net_wpm(match["correct_words"], ms)
    result["wpm"] = wpm
    if wpm > MAX_VOICE_WPM:
        result["error"] = (
            f"That is faster than {MAX_VOICE_WPM} wpm and does not count. "
            "Read the passage aloud at a normal pace."
        )
        return result
    if match["accuracy"] < MIN_ACCURACY:
        result["error"] = (
            f"Only {match['accuracy']}% of the words matched. You need at least "
            f"{int(MIN_ACCURACY)}% for a fair result. Try the dictation round again."
        )
        return result
    if wpm < TYPING_WPM_MIN:
        result["error"] = (
            f"That is slower than {TYPING_WPM_MIN} wpm, which is too slow to count. "
            "Read the passage aloud at a normal pace and try again."
        )
        return result
    result["valid"] = True
    return result


def evaluate(
    passage_id: str,
    typed_text: str,
    typed_ms: Any,
    spoken_text: str | None = None,
    spoken_ms: Any = 0,
    insert_ms: Any = 0,
) -> dict[str, Any]:
    """Score a test attempt. Invalid rounds include an error message."""
    passage = get_passage(passage_id)
    if passage is None:
        raise ValueError("Unknown passage.")
    typing = score_typing(passage["text"], typed_text, typed_ms)
    voice = None
    if spoken_text is not None and str(spoken_text).strip():
        voice = score_voice(passage["text"], spoken_text, spoken_ms)
        voice["insert_ms"] = max(0, _as_int(insert_ms))
    speedup = None
    time_saved_seconds = None
    if voice is not None and voice["valid"] and typing["valid"] and typing["wpm"] > 0:
        # How many times faster dictation is than typing (voice_wpm / typing_wpm).
        speedup = round(voice["wpm"] / typing["wpm"], 2)
        time_saved_seconds = round(
            max(0.0, (typing["ms"] - (voice["ms"] + voice["insert_ms"])) / 1000.0), 1
        )
    return {
        "passage": {"id": passage["id"], "title": passage["title"]},
        "typing": typing,
        "voice": voice,
        "speedup": speedup,
        "time_saved_seconds": time_saved_seconds,
    }


def build_record(
    passage_id: str,
    typed_text: str,
    typed_ms: Any,
    spoken_text: str | None = None,
    spoken_ms: Any = 0,
    insert_ms: Any = 0,
    taken_at: Any = None,
    attempt: Any = 1,
) -> dict[str, Any]:
    """Build the saved record for a valid attempt. Raises ValueError if a round does not count."""
    result = evaluate(passage_id, typed_text, typed_ms, spoken_text, spoken_ms, insert_ms)
    typing = result["typing"]
    if not typing["valid"]:
        raise ValueError(typing["error"] or "The typing round did not count.")
    voice = result["voice"]
    if voice is not None and not voice["valid"]:
        raise ValueError(voice["error"] or "The dictation round did not count.")
    when = time.time() if taken_at is None else taken_at
    record: dict[str, Any] = {
        "taken_at": max(0, _as_int(when)),
        "passage_id": result["passage"]["id"],
        "attempt": max(1, _as_int(attempt, 1)),
        "typing": {k: typing[k] for k in ("wpm", "accuracy", "ms", "correct_words", "total_words", "words")},
        "voice": None,
        "speedup": None,
        "time_saved_seconds": None,
    }
    if voice is not None:
        record["voice"] = {
            k: voice[k] for k in ("wpm", "accuracy", "ms", "insert_ms", "correct_words", "total_words", "words")
        }
        record["speedup"] = result["speedup"]
        record["time_saved_seconds"] = result["time_saved_seconds"]
    return record


def normalize_speed_test(value: Any) -> dict[str, Any]:
    """Keep only a valid saved test record; return {} for anything else."""
    if not isinstance(value, dict):
        return {}
    passage_id = str(value.get("passage_id") or "").strip()
    if passage_id not in PASSAGE_IDS:
        return {}
    raw_typing = value.get("typing")
    if not isinstance(raw_typing, dict):
        return {}
    typing = {
        "wpm": _as_int(raw_typing.get("wpm")),
        "accuracy": _norm_accuracy(raw_typing.get("accuracy")),
        "ms": _norm_int(raw_typing.get("ms"), 0, 86_400_000),
        "correct_words": _norm_int(raw_typing.get("correct_words"), 0, 100000),
        "total_words": _norm_int(raw_typing.get("total_words"), 0, 100000),
        "words": _norm_int(raw_typing.get("words"), 0, 100000),
    }
    if not (TYPING_WPM_MIN <= typing["wpm"] <= TYPING_WPM_MAX) or typing["ms"] <= 0 or typing["total_words"] <= 0:
        return {}
    record: dict[str, Any] = {
        "taken_at": _norm_int(value.get("taken_at"), 0, 4_000_000_000),
        "passage_id": passage_id,
        "attempt": _norm_int(value.get("attempt"), 1, 1_000_000, 1),
        "typing": typing,
        "voice": None,
        "speedup": None,
        "time_saved_seconds": None,
    }
    raw_voice = value.get("voice")
    if isinstance(raw_voice, dict):
        voice = {
            "wpm": _as_int(raw_voice.get("wpm")),
            "accuracy": _norm_accuracy(raw_voice.get("accuracy")),
            "ms": _norm_int(raw_voice.get("ms"), 0, 86_400_000),
            "insert_ms": _norm_int(raw_voice.get("insert_ms"), 0, 600_000),
            "correct_words": _norm_int(raw_voice.get("correct_words"), 0, 100000),
            "total_words": _norm_int(raw_voice.get("total_words"), 0, 100000),
            "words": _norm_int(raw_voice.get("words"), 0, 100000),
        }
        if TYPING_WPM_MIN <= voice["wpm"] <= MAX_VOICE_WPM and voice["ms"] > 0:
            record["voice"] = voice
            # Recompute the comparison from the saved numbers so it always agrees.
            record["speedup"] = round(voice["wpm"] / typing["wpm"], 2)
            record["time_saved_seconds"] = round(
                max(0.0, (typing["ms"] - (voice["ms"] + voice["insert_ms"])) / 1000.0), 1
            )
    return record
