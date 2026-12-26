"""Local dictation insights: pace, activity, and a talk profile.

Everything here is simple counting on the saved history on this PC. There are
no network calls and no AI model. The talk profile looks at the raw transcript
(when saved) to see how you speak, and at the cleaned text to see what you
write. Word counts are estimates.
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable

# Words per minute assumed for an average keyboard typist. It is used for the
# "time saved" estimate until the user measures their own speed in the fair
# speed test (see speedtest.py and Config.typing_wpm).
TYPING_WPM = 40
TYPING_WPM_MIN = 10
TYPING_WPM_MAX = 250


def typing_baseline(typing_wpm: Any) -> tuple[int, str]:
    """Return (typing wpm, source) for time-saved estimates.

    A measured typing speed in the valid range wins and has source "test".
    Zero, None or an out-of-range value falls back to the 40 wpm average.
    """
    try:
        value = int(typing_wpm or 0)
    except (TypeError, ValueError):
        value = 0
    if TYPING_WPM_MIN <= value <= TYPING_WPM_MAX:
        return value, "test"
    return TYPING_WPM, "default"

# A timed session counts for pace only when it has enough words and time to be
# meaningful. Short taps ("Yes.") would otherwise give wild numbers.
PACE_MIN_WORDS = 3
PACE_MIN_MS = 1000

_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

FILLER_PHRASES = (
    "you know", "i mean", "sort of", "kind of", "basically", "actually",
    "literally", "um", "uh", "uhm", "erm", "hmm",
)
HEDGE_PHRASES = (
    "maybe", "probably", "perhaps", "i think", "i guess", "i suppose",
    "might", "hopefully", "i feel like",
)
POLITE_PHRASES = (
    "please", "thank you", "thanks", "appreciate", "sorry", "cheers", "kindly",
)

# Words to learn: a small hand-written list with a short meaning and an example
# sentence. Insights picks a few each day based on the date, so no network or
# AI model is needed.
VOCABULARY_WORDS = (
    {"word": "concise", "meaning": "short and clear, with no extra words",
     "example": "Keep the update concise so the team reads it fast."},
    {"word": "clarify", "meaning": "to make something easier to understand",
     "example": "Can you clarify which date we agreed on?"},
    {"word": "prioritize", "meaning": "to put the most important thing first",
     "example": "Let us prioritize the fixes that block the release."},
    {"word": "feasible", "meaning": "possible to do",
     "example": "That plan is feasible if we start on Monday."},
    {"word": "reliable", "meaning": "works well every time",
     "example": "We need a reliable backup before the launch."},
    {"word": "efficient", "meaning": "does the job with little waste",
     "example": "This is a more efficient way to sort the files."},
    {"word": "accurate", "meaning": "correct and exact",
     "example": "Please keep the numbers accurate in the report."},
    {"word": "tentative", "meaning": "not final yet",
     "example": "We set a tentative date for Thursday."},
    {"word": "relevant", "meaning": "connected to the topic",
     "example": "Add only the relevant details to the summary."},
    {"word": "sufficient", "meaning": "enough for what is needed",
     "example": "Two hours of testing should be sufficient."},
    {"word": "consider", "meaning": "to think about carefully",
     "example": "Please consider the other option before you decide."},
    {"word": "suggest", "meaning": "to offer an idea",
     "example": "I suggest we test the installer first."},
    {"word": "confirm", "meaning": "to say that something is true or fixed",
     "example": "Please confirm the meeting time by noon."},
    {"word": "resolve", "meaning": "to fix a problem or finish a question",
     "example": "We will resolve the login issue today."},
    {"word": "improve", "meaning": "to make better",
     "example": "These small changes will improve the guide."},
    {"word": "maintain", "meaning": "to keep something in good shape",
     "example": "It is easier to maintain code with clear names."},
    {"word": "outcome", "meaning": "the result of something",
     "example": "The outcome of the test was positive."},
    {"word": "approach", "meaning": "a way to do something",
     "example": "Your approach to the problem is simple and clear."},
    {"word": "context", "meaning": "the details around a subject",
     "example": "Give a little context before you share the numbers."},
    {"word": "perspective", "meaning": "a way of looking at something",
     "example": "Thanks for sharing your perspective on the plan."},
    {"word": "summary", "meaning": "a short version of the main points",
     "example": "Send a short summary at the end of the call."},
    {"word": "deadline", "meaning": "the latest time to finish something",
     "example": "The deadline for comments is Friday."},
    {"word": "estimate", "meaning": "a careful guess of time or cost",
     "example": "Can you estimate how long the fix will take?"},
    {"word": "verify", "meaning": "to check that something is correct",
     "example": "Please verify the address before we send it."},
    {"word": "adapt", "meaning": "to change to fit a new situation",
     "example": "We can adapt the plan if the schedule moves."},
    {"word": "brief", "meaning": "short in time or words",
     "example": "Keep the message brief and friendly."},
    {"word": "allocate", "meaning": "to set aside for a purpose",
     "example": "We should allocate more time for testing."},
    {"word": "streamline", "meaning": "to make a process simpler and faster",
     "example": "The new template will streamline our updates."},
    {"word": "consistent", "meaning": "the same in style or behavior",
     "example": "Keep the format consistent across all slides."},
    {"word": "flexible", "meaning": "able to change when needed",
     "example": "Our schedule is flexible on Wednesday."},
    {"word": "milestone", "meaning": "an important step in a project",
     "example": "Finishing the draft is a big milestone."},
    {"word": "feedback", "meaning": "comments that help someone improve",
     "example": "I would love your feedback on the new layout."},
)

# Stronger options for common words (from the profile's top words).
WORD_UPGRADES = {
    "good": ("effective", "strong"),
    "great": ("excellent", "remarkable"),
    "bad": ("weak", "unclear"),
    "big": ("large", "major"),
    "small": ("minor", "brief"),
    "stuff": ("details", "material"),
    "make": ("build", "create"),
    "made": ("built", "created"),
    "help": ("assist", "support"),
    "show": ("demonstrate", "present"),
    "start": ("begin",),
    "end": ("finish",),
    "send": ("share", "deliver"),
    "fix": ("resolve", "repair"),
    "check": ("verify", "review"),
    "fast": ("quick", "rapid"),
    "easy": ("simple", "straightforward"),
    "hard": ("difficult", "challenging"),
    "new": ("fresh", "recent"),
    "old": ("earlier", "outdated"),
    "problem": ("issue", "challenge"),
    "idea": ("concept", "proposal"),
    "plan": ("approach", "schedule"),
}

# A short tip for each filler word or phrase from the talk profile.
FILLER_TIPS = {
    "basically": "Go straight to the point.",
    "actually": "Say the point directly, or drop the word.",
    "literally": "Use it only for the exact meaning, or drop it.",
    "really": "Use a stronger word, or drop it.",
    "you know": "Pause instead of filling the gap.",
    "i mean": "Restate the point in one short sentence.",
    "sort of": "Say 'somewhat', or be direct.",
    "kind of": "Say 'somewhat', or be direct.",
    "um": "Pause quietly for a second.",
    "uh": "Pause quietly for a second.",
    "uhm": "Pause quietly for a second.",
    "erm": "Pause quietly for a second.",
    "hmm": "Pause quietly for a second.",
}

FILLER_WORD_SET = {"um", "uh", "uhm", "erm", "hmm"}
FILLER_BIGRAMS = {("you", "know"), ("i", "mean"), ("sort", "of"), ("kind", "of")}
# Two-word phrases that are worth showing even though one word is common
# ("follow up", "thank you"). Other pairs with a stopword are dropped.
PHRASE_ALLOW = frozenset({
    ("follow", "up"), ("thank", "you"), ("check", "in"), ("log", "in"),
    ("sign", "in"), ("sign", "up"), ("reach", "out"), ("set", "up"),
    ("back", "up"), ("write", "down"), ("pick", "up"), ("send", "out"),
    ("look", "up"), ("turn", "on"), ("turn", "off"), ("catch", "up"),
    ("fill", "in"), ("work", "on"), ("go", "ahead"), ("come", "up"),
})

STOPWORDS = frozenset("""
a able about above after again against all almost also am an and any anyone anything are
aren't around as at back be because been before being below between both but by can can't
cannot could couldn't did didn't do does doesn't doing don't down during each either else
even ever every few for from further get gets getting go goes going gone got gotta had
hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him
himself his how how's i i'd i'll i'm i've if im in into is isn't it it's its itself just
let let's like likely may maybe me might more most much must mustn't my myself need needs
no nor not now of off oh ok okay on once one only or other ought our ours ourselves out
over own perhaps please quite rather really right said same say says shall she she'd
she'll she's should shouldn't so some something still such than thank thanks that that's
the their theirs them themselves then there there's these they they'd they'll they're
they've thing things think this those though through thus to too under until up upon us
use used using very wanna want was wasn't way we we'd we'll we're we've well were weren't
what what's when when's where where's whether which while who who's whom why why's will
with won't would wouldn't yeah yes yet you you'd you'll you're you've your yours yourself
yourselves
""".split())

_PHRASE_PATTERNS: dict[tuple[str, ...], re.Pattern] = {}


def count_words(text: str) -> int:
    """Whitespace word count, the same rule the Hub uses for 'Words today'."""
    return len(str(text or "").split())


def words_per_minute(words: int, duration_ms: int) -> int:
    """Speaking pace for one dictation. 0 when the clip is too short to tell.

    The bar, caption, history and Insights pace stats all use the same gate:
    at least PACE_MIN_WORDS words and PACE_MIN_MS of speech.
    """
    if words < PACE_MIN_WORDS or duration_ms < PACE_MIN_MS:
        return 0
    return int(round(words * 60000.0 / duration_ms))


def _phrase_pattern(phrases: tuple[str, ...]) -> re.Pattern:
    cached = _PHRASE_PATTERNS.get(phrases)
    if cached is None:
        parts = [re.escape(p).replace(r"\ ", r"\s+") for p in sorted(phrases, key=len, reverse=True)]
        cached = re.compile(r"(?<![\w'])(?:" + "|".join(parts) + r")(?![\w'])")
        _PHRASE_PATTERNS[phrases] = cached
    return cached


def _normalize(text: str) -> str:
    return str(text or "").replace("’", "'").lower()


def count_phrases(text: str, phrases: tuple[str, ...]) -> Counter:
    """Count non-overlapping phrase matches. Multi-word phrases win over parts."""
    return Counter(m.group(0) for m in _phrase_pattern(phrases).finditer(_normalize(text)))


def tokens(text: str) -> list[str]:
    """Lowercase word tokens with straight apostrophes."""
    return [m.group(0).replace("’", "'").lower() for m in _WORD_RE.finditer(str(text or ""))]


def _alpha_words(toks: Iterable[str]) -> list[str]:
    return [t for t in toks if any(ch.isalpha() for ch in t)]


def _entry_text(entry: dict[str, Any]) -> str:
    return str(entry.get("text") or "").strip()


def _entry_words(entry: dict[str, Any], text: str) -> int:
    try:
        stored = int(entry.get("words") or 0)
    except (TypeError, ValueError):
        stored = 0
    return stored if stored > 0 else count_words(text)


def _entry_wpm(entry: dict[str, Any], words: int, duration_ms: int) -> int:
    try:
        stored = int(entry.get("wpm") or 0)
    except (TypeError, ValueError):
        stored = 0
    if stored > 0:
        return stored
    if duration_ms >= PACE_MIN_MS and words > 0:
        return words_per_minute(words, duration_ms)
    return 0


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _median(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return int(ordered[mid])
    return int(round((ordered[mid - 1] + ordered[mid]) / 2.0))


def _period_for_hour(hour: int) -> str:
    if 5 <= hour <= 11:
        return "morning"
    if 12 <= hour <= 16:
        return "afternoon"
    if 17 <= hour <= 21:
        return "evening"
    return "night"


def _rate(count: int, total: int) -> float:
    return round(100.0 * count / total, 1) if total > 0 else 0.0


def _streaks(active_days: set[date], today: date) -> tuple[int, int]:
    """Return (current streak, longest streak) over active local days."""
    current = 0
    cursor: date | None = None
    if today in active_days:
        cursor = today
    elif (today - timedelta(days=1)) in active_days:
        cursor = today - timedelta(days=1)
    while cursor is not None and cursor in active_days:
        current += 1
        cursor -= timedelta(days=1)

    longest = 0
    run = 0
    previous: date | None = None
    for day in sorted(active_days):
        if previous is not None and (day - previous).days == 1:
            run += 1
        else:
            run = 1
        longest = max(longest, run)
        previous = day
    return current, longest


def _pace_section(timed: list[dict[str, Any]], dictations: int,
                  typing_wpm: int = TYPING_WPM, typing_source: str = "default",
                  typing_test_at: int = 0) -> dict[str, Any]:
    if timed:
        total_timed_words = sum(t["words"] for t in timed)
        total_ms = sum(t["duration_ms"] for t in timed)
        total_latency_ms = sum(t["latency_ms"] for t in timed)
        avg_wpm = int(round(total_timed_words * 60000.0 / total_ms)) if total_ms > 0 else None
        wpms = [t["wpm"] for t in timed]
        speaking_seconds = round(total_ms / 1000.0, 1)
        typing_seconds = total_timed_words * 60.0 / typing_wpm
        spent_seconds = speaking_seconds + total_latency_ms / 1000.0
        saved_seconds = round(max(0.0, typing_seconds - spent_seconds), 1)
        last = timed[-1]
        pace = {
            "avg_wpm": avg_wpm,
            "median_wpm": _median(wpms),
            "best_wpm": max(wpms),
            "last_wpm": last["wpm"],
            "avg_duration_sec": round(total_ms / 1000.0 / len(timed), 1) if timed else None,
            "avg_words_per_dictation": round(total_timed_words / len(timed), 1) if timed else None,
            "speaking_seconds": speaking_seconds,
            "typing_wpm": typing_wpm,
            "typing_wpm_source": typing_source,
            "typing_test_at": typing_test_at,
            "time_saved_seconds": saved_seconds,
            "time_saved_minutes": round(saved_seconds / 60.0, 1),
            "sessions_timed": len(timed),
            "untimed": max(0, dictations - len(timed)),
            "wpm_history": [
                {
                    "ts": t["ts"],
                    "wpm": t["wpm"],
                    "words": t["words"],
                    "app": t["app"],
                    "duration_ms": t["duration_ms"],
                }
                for t in timed[-20:]
            ],
        }
    else:
        pace = {
            "avg_wpm": None, "median_wpm": None, "best_wpm": None, "last_wpm": None,
            "avg_duration_sec": None, "avg_words_per_dictation": None,
            "speaking_seconds": 0.0, "typing_wpm": typing_wpm,
            "typing_wpm_source": typing_source, "typing_test_at": typing_test_at,
            "time_saved_seconds": 0.0, "time_saved_minutes": 0.0,
            "sessions_timed": 0, "untimed": dictations, "wpm_history": [],
        }
    return pace


def _activity_section(entries: list[dict[str, Any]], now_ts: float) -> dict[str, Any]:
    today = date.fromtimestamp(now_ts)
    by_day: dict[date, list[int]] = defaultdict(lambda: [0, 0])  # date -> [dictations, words]
    by_hour = [0] * 24
    by_app: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # app -> [words, dictations]
    total_words = 0
    first_ts = 0
    last_ts = 0

    for entry in entries:
        ts = _to_int(entry.get("ts"))
        text = _entry_text(entry)
        words = _entry_words(entry, text)
        app = str(entry.get("app") or "").strip() or "Unknown app"
        by_app[app][0] += words
        by_app[app][1] += 1
        total_words += words
        if ts > 0:
            first_ts = ts if first_ts == 0 else min(first_ts, ts)
            last_ts = max(last_ts, ts)
            day = date.fromtimestamp(ts)
            by_day[day][0] += 1
            by_day[day][1] += words
            by_hour[datetime.fromtimestamp(ts).hour] += words

    daily = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        counts = by_day.get(day)
        daily.append({
            "date": day.isoformat(),
            "dictations": counts[0] if counts else 0,
            "words": counts[1] if counts else 0,
        })

    active = {d for d, counts in by_day.items() if counts[0] > 0}
    streak, longest = _streaks(active, today)

    best_day = None
    if by_day:
        day, counts = max(by_day.items(), key=lambda item: (item[1][1], item[0]))
        if counts[1] > 0 or counts[0] > 0:
            best_day = {"date": day.isoformat(), "words": counts[1], "dictations": counts[0]}

    peak_hour = None
    peak_period = None
    if total_words > 0:
        peak_hour = max(range(24), key=lambda h: (by_hour[h], -h))
        period_totals: Counter = Counter()
        for hour, words in enumerate(by_hour):
            period_totals[_period_for_hour(hour)] += words
        if period_totals:
            peak_period = period_totals.most_common(1)[0][0]

    top_apps = []
    for app, (words, count) in sorted(by_app.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0].lower()))[:6]:
        top_apps.append({
            "app": app,
            "words": words,
            "dictations": count,
            "share": round(100.0 * words / total_words, 1) if total_words > 0 else 0.0,
        })

    return {
        "days": 14,
        "daily": daily,
        "active_days": len(active),
        "streak_days": streak,
        "longest_streak": longest,
        "best_day": best_day,
        "by_hour": by_hour,
        "peak_hour": peak_hour,
        "peak_period": peak_period,
        "top_apps": top_apps,
        "first_ts": first_ts,
        "last_ts": last_ts,
    }


def _profile_section(entries: list[dict[str, Any]]) -> dict[str, Any]:
    texts = [_entry_text(e) for e in entries if _entry_text(e)]
    raws = [str(e.get("raw") or "").strip() or _entry_text(e) for e in entries if _entry_text(e)]
    has_raw = any(str(e.get("raw") or "").strip() for e in entries)
    raw_join = " ".join(raws)
    text_join = " ".join(texts)

    raw_tokens = _alpha_words(tokens(raw_join))
    clean_tokens = _alpha_words(tokens(text_join))
    words_analyzed = len(clean_tokens)
    raw_word_count = len(raw_tokens)

    # Sentences come from the cleaned text (cleanup restores punctuation).
    sentences: list[str] = []
    for text in texts:
        for part in _SENTENCE_SPLIT_RE.split(text):
            part = part.strip()
            if part and _alpha_words(tokens(part)):
                sentences.append(part)
    sentence_count = len(sentences)
    sentence_words = [_alpha_words(tokens(s)) for s in sentences]
    avg_sentence_words = round(sum(len(w) for w in sentence_words) / sentence_count, 1) if sentence_count else None
    question_count = sum(1 for s in sentences if s.rstrip("\"'”’)").endswith("?"))
    exclaim_count = sum(1 for s in sentences if s.rstrip("\"'”’)").endswith("!"))
    question_rate = _rate(question_count, sentence_count)
    exclamation_rate = _rate(exclaim_count, sentence_count)

    # Speech habits come from the raw transcript, so cleanup does not hide them.
    filler_counter = count_phrases(raw_join, FILLER_PHRASES)
    filler_total = sum(filler_counter.values())
    filler_rate = _rate(filler_total, raw_word_count)
    fillers = [
        {"word": word, "count": count}
        for word, count in sorted(filler_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    ]
    hedge_counter = count_phrases(raw_join, HEDGE_PHRASES)
    hedge_rate = _rate(sum(hedge_counter.values()), raw_word_count)
    polite_counter = count_phrases(raw_join, POLITE_PHRASES)
    polite_rate = _rate(sum(polite_counter.values()), raw_word_count)

    # What you write: content words and variety.
    content_counter = Counter(
        t for t in clean_tokens if len(t) >= 3 and t not in STOPWORDS and any(ch.isalpha() for ch in t)
    )
    top_words = [
        {"word": word, "count": count}
        for word, count in sorted(content_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
        if count >= 1
    ]
    unique_words = len(set(clean_tokens))
    vocabulary_richness = _rate(unique_words, words_analyzed)
    avg_word_length = round(sum(len(t) for t in clean_tokens) / words_analyzed, 1) if words_analyzed else None

    # Pronouns: count "i'm", "we'll", "you're" with their base word.
    bases = [t.replace("’", "'").split("'")[0] for t in clean_tokens]
    base_counter = Counter(bases)
    i_rate = _rate(base_counter["i"], words_analyzed)
    we_rate = _rate(base_counter["we"], words_analyzed)
    you_rate = _rate(base_counter["you"], words_analyzed)

    # Repeated phrases: content bigrams from raw speech, without fillers.
    bigrams: Counter = Counter()
    for first, second in zip(raw_tokens, raw_tokens[1:]):
        if first in FILLER_WORD_SET or second in FILLER_WORD_SET:
            continue
        if (first, second) in FILLER_BIGRAMS:
            continue
        if (first in STOPWORDS or second in STOPWORDS) and (first, second) not in PHRASE_ALLOW:
            continue
        if first == second:
            continue
        bigrams[(first, second)] += 1
    repeated_phrases = [
        {"phrase": f"{pair[0]} {pair[1]}", "count": count}
        for pair, count in sorted(bigrams.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        if count >= 2
    ]

    return {
        "summary": "",
        "traits": [],
        "avg_sentence_words": avg_sentence_words,
        "sentences": sentence_count,
        "question_rate": question_rate,
        "exclamation_rate": exclamation_rate,
        "filler_rate": filler_rate,
        "fillers": fillers,
        "filler_total": filler_total,
        "hedge_rate": hedge_rate,
        "polite_rate": polite_rate,
        "top_words": top_words,
        "repeated_phrases": repeated_phrases,
        "unique_words": unique_words,
        "vocabulary_richness": vocabulary_richness,
        "avg_word_length": avg_word_length,
        "words_analyzed": words_analyzed,
        "raw_words": raw_word_count,
        "pronoun_i_rate": i_rate,
        "pronoun_we_rate": we_rate,
        "pronoun_you_rate": you_rate,
        "has_raw": has_raw,
    }


def _build_traits(pace: dict[str, Any], profile: dict[str, Any]) -> list[dict[str, str]]:
    traits: list[dict[str, str]] = []
    avg = pace.get("avg_wpm")
    if avg:
        if avg >= 165:
            label = "Fast talker"
        elif avg >= 135:
            label = "Quick pace"
        elif avg >= 100:
            label = "Steady pace"
        else:
            label = "Unhurried pace"
        traits.append({"label": label, "detail": f"You average {avg} words per minute."})

    avg_sentence = profile.get("avg_sentence_words")
    if avg_sentence is not None and profile.get("sentences", 0) > 0:
        if avg_sentence <= 9:
            label, desc = "Short and direct", f"Your sentences average {avg_sentence} words."
        elif avg_sentence >= 20:
            label, desc = "Long and flowing", f"Your sentences average {avg_sentence} words."
        else:
            label, desc = "Balanced sentences", f"Your sentences average {avg_sentence} words."
        traits.append({"label": label, "detail": desc})

    habits: list[dict[str, str]] = []
    words_analyzed = profile.get("words_analyzed", 0)
    sentence_count = profile.get("sentences", 0)
    raw_words = profile.get("raw_words", 0)

    if raw_words >= 15 and profile.get("filler_rate", 0) >= 4.0:
        habits.append({
            "label": "Thinking out loud",
            "detail": (f"About {profile['filler_rate']} filler words per 100 words in your raw speech. "
                       "FreeFlow removes most of them before it types."),
        })
    if sentence_count >= 3 and profile.get("question_rate", 0) >= 12.0:
        habits.append({
            "label": "Question asker",
            "detail": f"{profile['question_rate']}% of your sentences are questions.",
        })
    if raw_words >= 10 and profile.get("polite_rate", 0) >= 1.2:
        habits.append({
            "label": "Polite",
            "detail": (f"About {profile['polite_rate']} polite words per 100 words, "
                       "like “please” and “thanks”."),
        })
    if sentence_count >= 3 and profile.get("exclamation_rate", 0) >= 8.0:
        habits.append({
            "label": "Enthusiastic",
            "detail": f"{profile['exclamation_rate']}% of your sentences are exclamations.",
        })
    if raw_words >= 20 and profile.get("pronoun_we_rate", 0) > profile.get("pronoun_i_rate", 0) \
            and profile.get("pronoun_we_rate", 0) >= 0.8:
        habits.append({
            "label": "Team player",
            "detail": "You say “we” more often than “I”.",
        })
    elif words_analyzed >= 20 and profile.get("pronoun_i_rate", 0) >= 4.0 \
            and profile.get("pronoun_i_rate", 0) >= 2.5 * max(profile.get("pronoun_we_rate", 0.0), 0.2):
        habits.append({
            "label": "Personal voice",
            "detail": "You speak from your own point of view: “I” comes up often.",
        })
    if words_analyzed >= 60 and profile.get("vocabulary_richness", 0) >= 62.0:
        habits.append({
            "label": "Varied vocabulary",
            "detail": f"{profile['vocabulary_richness']}% of your words are unique.",
        })

    traits.extend(habits[:2])
    return traits[:4]


def _build_summary(pace: dict[str, Any], profile: dict[str, Any], dictations: int,
                   total_words: int) -> str:
    if dictations <= 0:
        return ""
    avg = pace.get("avg_wpm")
    avg_sentence = profile.get("avg_sentence_words")
    style = "in clear, medium-length sentences"
    if avg_sentence is not None and profile.get("sentences", 0) > 0:
        if avg_sentence <= 9:
            style = "in short, direct bursts"
        elif avg_sentence >= 20:
            style = "in long, flowing sentences"
    if avg:
        if avg >= 165:
            pace_text = " at a fast pace"
        elif avg >= 135:
            pace_text = " at a quick pace"
        elif avg >= 100:
            pace_text = " at a steady pace"
        else:
            pace_text = " at an unhurried pace"
    else:
        pace_text = ""
    parts = [f"You dictate {style}{pace_text}."]

    extras: list[str] = []
    if profile.get("filler_rate", 0) >= 4.0 and profile.get("raw_words", 0) >= 15:
        extras.append("You think out loud, with a few filler words that FreeFlow cleans up.")
    if profile.get("question_rate", 0) >= 12.0 and profile.get("sentences", 0) >= 3:
        extras.append("You often phrase things as questions.")
    if profile.get("polite_rate", 0) >= 1.2 and profile.get("raw_words", 0) >= 10:
        extras.append("You keep things polite.")
    if profile.get("exclamation_rate", 0) >= 8.0 and profile.get("sentences", 0) >= 3:
        extras.append("You keep things upbeat.")
    parts.extend(extras[:2])
    if total_words < 15:
        parts.append("Speak a little more to make this profile more accurate.")
    return " ".join(parts)


def _trends_section(ordered: list[dict[str, Any]], now_ts: float, streak_days: int = 0,
                    any_dictations: bool = True) -> dict[str, Any]:
    """Weekly totals for the last 8 weeks (Monday-Sunday) and a short recap."""
    today = date.fromtimestamp(now_ts)
    this_monday = today - timedelta(days=today.weekday())
    weeks = [this_monday - timedelta(days=7 * offset) for offset in range(7, -1, -1)]
    buckets = {w: {"words": 0, "dictations": 0, "timed_words": 0, "timed_ms": 0} for w in weeks}
    for entry in ordered:
        text = _entry_text(entry)
        if not text:
            continue
        ts = _to_int(entry.get("ts"))
        if ts <= 0:
            continue
        day = date.fromtimestamp(ts)
        week = day - timedelta(days=day.weekday())
        bucket = buckets.get(week)
        if bucket is None:
            continue
        words = _entry_words(entry, text)
        bucket["words"] += words
        bucket["dictations"] += 1
        ok = entry.get("ok", True) is not False
        duration_ms = max(0, _to_int(entry.get("duration_ms")))
        wpm = _entry_wpm(entry, words, duration_ms)
        if ok and words >= PACE_MIN_WORDS and duration_ms >= PACE_MIN_MS and wpm > 0:
            bucket["timed_words"] += words
            bucket["timed_ms"] += duration_ms

    def pack(week: date) -> dict[str, Any]:
        data = buckets[week]
        avg = int(round(data["timed_words"] * 60000.0 / data["timed_ms"])) if data["timed_ms"] > 0 else None
        return {
            "start": week.isoformat(),
            "label": f"{week.strftime('%b')} {week.day}",
            "words": data["words"], "dictations": data["dictations"], "avg_wpm": avg,
        }

    week_rows = [pack(week) for week in weeks]
    current = week_rows[-1]
    previous_start = this_monday - timedelta(days=7)
    previous = week_rows[-2] if len(week_rows) > 1 else {
        "start": previous_start.isoformat(), "label": f"{previous_start.strftime('%b')} {previous_start.day}",
        "words": 0, "dictations": 0, "avg_wpm": None,
    }
    recap: list[str] = []
    if not any_dictations:
        recap = []
    elif current["dictations"] > 0:
        line = (f"This week: {current['dictations']} dictation{'' if current['dictations'] == 1 else 's'}, "
                f"{current['words']} word{'' if current['words'] == 1 else 's'}")
        if current["avg_wpm"]:
            line += f", {current['avg_wpm']} wpm average"
        recap.append(line + ".")
    else:
        recap.append("No dictations yet this week.")
    diff = current["words"] - previous["words"]
    if not any_dictations:
        pass
    elif previous["dictations"] == 0 and current["dictations"] > 0:
        recap.append("Last week had no dictations.")
    elif previous["dictations"] > 0:
        if diff > 0:
            recap.append(f"That is {diff} word{'' if diff == 1 else 's'} more than last week.")
        elif diff < 0:
            recap.append(f"That is {abs(diff)} word{'' if abs(diff) == 1 else 's'} fewer than last week.")
        else:
            recap.append("That is the same word count as last week.")
    if any_dictations and streak_days >= 2:
        recap.append(f"You are on a {streak_days}-day streak.")
    return {
        "weeks": week_rows,
        "this_week": {"words": current["words"], "dictations": current["dictations"], "avg_wpm": current["avg_wpm"]},
        "last_week": {"words": previous["words"], "dictations": previous["dictations"], "avg_wpm": previous["avg_wpm"]},
        "recap": recap,
    }


_EXCLUDED_PROPER = frozenset(
    "monday tuesday wednesday thursday friday saturday sunday "
    "january february march april may june july august september october november december".split()
)
_TOKEN_CASE_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


def _dictionary_suggestions(ordered: list[dict[str, Any]], dictionary: dict[str, str] | None) -> list[dict[str, Any]]:
    """Names, acronyms and mixed-case terms worth adding to the dictionary."""
    existing = {str(k).strip().lower() for k in (dictionary or {})}
    existing |= {str(v).strip().lower() for v in (dictionary or {}).values()}
    # First pass: which tokens look like names, acronyms or mixed-case terms?
    # A plain capitalized word counts only when it appears away from a sentence start.
    occurrences: list[tuple[int, str, bool]] = []
    strong: set[str] = set()
    proper_mid: set[str] = set()
    for index, entry in enumerate(ordered):
        text = _entry_text(entry)
        if not text:
            continue
        for match in _TOKEN_CASE_RE.finditer(text):
            token = match.group(0).replace("’", "'")
            low = token.lower()
            if len(token) < 2 or len(token) > 30 or low in STOPWORDS or low in existing or low in _EXCLUDED_PROPER:
                continue
            if not any(ch.isalpha() for ch in token):
                continue
            occurrences.append((index, token, low))
            if any(ch.isdigit() for ch in token):
                strong.add(low)
            elif token.isupper() and len(token) <= 8 and sum(ch.isalpha() for ch in token) >= 2:
                strong.add(low)
            elif any(ch.isupper() for ch in token[1:]) and any(ch.islower() for ch in token):
                strong.add(low)
            elif token[0].isupper() and token[1:].islower():
                prefix = text[:match.start()].rstrip()
                if prefix and prefix[-1] not in ".!?\n":
                    proper_mid.add(low)
    totals: Counter[str] = Counter()
    forms: dict[str, Counter[str]] = defaultdict(Counter)
    docs: dict[str, set[int]] = defaultdict(set)
    for index, token, low in occurrences:
        if low not in strong and low not in proper_mid:
            continue
        totals[low] += 1
        forms[low][token] += 1
        docs[low].add(index)
    rows = [
        {"word": forms[low].most_common(1)[0][0], "count": count, "dictations": len(docs[low])}
        for low, count in totals.items() if count >= 2
    ]
    rows.sort(key=lambda item: (-item["count"], -item["dictations"], item["word"].lower()))
    return rows[:8]


def _vocabulary_section(ordered: list[dict[str, Any]], profile: dict[str, Any],
                        dictionary: dict[str, str] | None, now_ts: float) -> dict[str, Any]:
    """Learn new words and upgrade common ones, using the talk profile and history."""
    known: set[str] = set()
    for key, value in (dictionary or {}).items():
        known.add(str(key).strip().lower())
        known.add(str(value).strip().lower())

    used: set[str] = set()
    for entry in ordered:
        text = _entry_text(entry)
        if text:
            used.update(t.lower() for t in _alpha_words(tokens(text)))

    # Words to try today: rotate the list by date and skip words you know or use.
    total = len(VOCABULARY_WORDS)
    day_index = int(now_ts // 86400)
    words: list[dict[str, Any]] = []
    seen: set[str] = set()
    if total:
        start = (day_index * 3) % total
        for step in range(total):
            item = VOCABULARY_WORDS[(start + step) % total]
            low = item["word"].lower()
            if low in seen or low in known or low in used:
                continue
            seen.add(low)
            words.append({"word": item["word"], "meaning": item["meaning"], "example": item["example"]})
            if len(words) == 3:
                break

    upgrades: list[dict[str, Any]] = []
    for item in profile.get("top_words") or []:
        word = str(item.get("word") or "").lower()
        count = int(item.get("count") or 0)
        options = WORD_UPGRADES.get(word)
        if not options or count < 2:
            continue
        if len(options) > 1:
            tip = f"Instead of “{word}” ({count}×), try “{options[0]}” or “{options[1]}”."
        else:
            tip = f"Instead of “{word}” ({count}×), try “{options[0]}”."
        upgrades.append({"word": word, "count": count, "alternatives": list(options), "tip": tip})
        if len(upgrades) == 4:
            break

    filler_tips: list[dict[str, Any]] = []
    for item in profile.get("fillers") or []:
        word = str(item.get("word") or "").lower()
        count = int(item.get("count") or 0)
        tip = FILLER_TIPS.get(word)
        if not tip:
            continue
        filler_tips.append({"filler": word, "count": count, "tip": tip, "line": f"“{word}” ({count}×): {tip}"})
        if len(filler_tips) == 4:
            break

    return {
        "words": words,
        "upgrades": upgrades,
        "filler_tips": filler_tips,
        "available": total,
        "learned": len(known),
    }


def build_insights(entries: Iterable[dict[str, Any]], now: float | None = None,
                   dictionary: dict[str, str] | None = None,
                   typing_wpm: int | None = None,
                   typing_test_at: int = 0) -> dict[str, Any]:
    """Build the Insights payload from saved history entries (any order).

    typing_wpm is the typing speed measured by the fair speed test. When it is
    None or out of range, "time saved" uses the 40 wpm average instead.
    """
    now_ts = float(time.time() if now is None else now)
    baseline_wpm, baseline_source = typing_baseline(typing_wpm)
    baseline_at = max(0, _to_int(typing_test_at))
    items: list[tuple[int, int, dict[str, Any]]] = []
    for index, entry in enumerate(entries or []):
        if isinstance(entry, dict):
            items.append((_to_int(entry.get("ts")), index, entry))
    # Work oldest-first so "latest" and chart order are stable.
    items.sort(key=lambda item: (item[0], item[1]))
    ordered = [entry for _, _, entry in items]

    total_words = 0
    dictations = 0
    delivered = 0
    failed = 0
    timed: list[dict[str, Any]] = []
    for ts, index, entry in items:
        text = _entry_text(entry)
        if not text:
            continue
        dictations += 1
        words = _entry_words(entry, text)
        total_words += words
        ok = entry.get("ok", True) is not False
        if ok:
            delivered += 1
        else:
            failed += 1
        duration_ms = max(0, _to_int(entry.get("duration_ms")))
        wpm = _entry_wpm(entry, words, duration_ms)
        if ok and words >= PACE_MIN_WORDS and duration_ms >= PACE_MIN_MS and wpm > 0:
            timed.append({
                "ts": ts,
                "order": index,
                "words": words,
                "duration_ms": duration_ms,
                "wpm": wpm,
                "app": str(entry.get("app") or "").strip(),
                "latency_ms": max(0, _to_int(entry.get("latency_ms"))),
            })

    pace = _pace_section(timed, dictations, baseline_wpm, baseline_source, baseline_at)
    activity = _activity_section(ordered, now_ts)
    profile = _profile_section(ordered)
    profile["traits"] = _build_traits(pace, profile)
    profile["summary"] = _build_summary(pace, profile, dictations, total_words)
    trends = _trends_section(ordered, now_ts, activity["streak_days"], dictations > 0)
    suggestions = _dictionary_suggestions(ordered, dictionary)
    vocabulary = _vocabulary_section(ordered, profile, dictionary, now_ts)

    return {
        "generated_at": int(now_ts),
        "has_data": dictations > 0,
        "totals": {
            "dictations": dictations,
            "delivered": delivered,
            "failed": failed,
            "words": total_words,
            "active_days": activity["active_days"],
            "first_ts": activity["first_ts"],
            "last_ts": activity["last_ts"],
        },
        "pace": pace,
        "activity": activity,
        "profile": profile,
        "trends": trends,
        "dictionary_suggestions": suggestions,
        "vocabulary": vocabulary,
    }
