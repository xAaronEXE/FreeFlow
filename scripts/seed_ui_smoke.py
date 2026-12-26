"""Seed a temporary FREEFLOW_HOME with sample data for Electron UI smoke screenshots."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path


def pace_entry(ts: int, text: str, raw: str, app: str, latency_ms: int, target_wpm: int,
               ok: bool = True) -> dict:
    """Build a history entry with realistic speaking time for a target pace."""
    words = len(text.split())
    duration_ms = max(500, int(round(words * 60000 / target_wpm)))
    wpm = int(round(words * 60000 / duration_ms))
    return {
        "ts": ts, "text": text, "raw": raw, "app": app, "latency_ms": latency_ms, "ok": ok,
        "duration_ms": duration_ms, "words": words, "wpm": wpm,
    }


def main() -> int:
    home = Path(sys.argv[1])
    home.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    tested_at = int((now - timedelta(days=2)).timestamp())
    config = {
        "onboarding_done": True,
        # A finished profile and a fair speed test: 47 wpm typing, 138 wpm with FreeFlow.
        "profile": {"name": "Alex", "use_case": "messages", "typing_level": "average", "updated_at": tested_at},
        "typing_wpm": 47,
        "speed_test": {
            "taken_at": tested_at,
            "passage_id": "morning",
            "attempt": 1,
            "typing": {"wpm": 47, "accuracy": 94.4, "ms": 65100, "correct_words": 51, "total_words": 54, "words": 54},
            "voice": {"wpm": 138, "accuracy": 96.3, "ms": 22600, "insert_ms": 410, "correct_words": 52, "total_words": 54, "words": 52},
            "speedup": 2.94,
            "time_saved_seconds": 42.1,
        },
        "dictionary": {
            "free flow": "FreeFlow",
            "kuber netties": "Kubernetes",
            "claude": "Claude",
        },
        "snippets": {
            "my email": "alex@example.com",
            "intro": "Hi, thanks for the quick call.\nI will send the notes today.",
        },
    }
    (home / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    def at(days_ago: int, hour: int, minute: int) -> int:
        day = (now - timedelta(days=days_ago)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        return int(day.timestamp())

    # Today's entries stay a few minutes in the past, whenever the smoke run happens.
    today_1 = int((now - timedelta(minutes=7)).timestamp())
    today_2 = int((now - timedelta(minutes=14)).timestamp())
    today_3 = int((now - timedelta(minutes=22)).timestamp())

    rows = [
        # --- today
        pace_entry(today_1, "Let’s meet at 7pm and send the notes to the team.",
                   "um let's meet at seven p m and send the notes to the team.", "Slack", 412, 150),
        pace_entry(today_2, "Can you please send me the release notes before Friday? Thank you!",
                   "um can you please send me the release notes before friday? thank you!", "Outlook", 503, 138),
        pace_entry(today_3, "The build passed all checks, so we can ship version 0.4 this afternoon.",
                   "so um i think the build passed all checks and we can ship version zero point four this afternoon.",
                   "Code", 476, 146),
        # --- yesterday (one failed insert into a password manager)
        pace_entry(at(1, 9, 40), "We should follow up with Priya about the migration on Monday.",
                   "um i think we should kind of follow up with priya about the migration on monday.",
                   "Outlook", 545, 142),
        pace_entry(at(1, 16, 5), "The password is in the shared vault.",
                   "the password is in the shared vault.", "Bitwarden", 300, 120, ok=False),
        pace_entry(at(1, 18, 20), "Make sure the follow up email goes out before the end of the day.",
                   "you know make sure the follow up email goes out before the end of the day.", "Notepad", 455, 151),
        # --- 2 days ago
        pace_entry(at(2, 9, 10), "Book a table for four people at eight o’clock on Saturday.",
                   "um book a table for four people at eight o'clock on saturday.", "Chrome", 638, 128),
        pace_entry(at(2, 14, 5), "Hi Alex, thanks for sending the draft. I will add my comments before Thursday.",
                   "hi alex thanks for sending the draft, um i will add my comments before thursday.",
                   "Outlook", 512, 148),
        pace_entry(at(2, 20, 30), "We need to make sure the dashboard shows the new numbers correctly.",
                   "we need to make sure the dashboard shows the new numbers correctly.", "Code", 431, 156),
        # --- 3 days ago
        pace_entry(at(3, 10, 20), "What time does the planning meeting start tomorrow?",
                   "um what time does the planning meeting start tomorrow?", "Slack", 388, 132),
        # --- 4 days ago
        pace_entry(at(4, 9, 5), "Please add the invoice to the shared folder. Thanks!",
                   "um please add the invoice to the shared folder. thanks!", "Outlook", 409, 137),
        pace_entry(at(4, 16, 40), "I mean, we can start with the smaller task and see how it goes.",
                   "i mean we can start with the smaller task and see how it goes.", "Notepad", 466, 150),
        # --- 5 days ago
        pace_entry(at(5, 21, 15), "Remind me to call the bank about the new card on Monday morning.",
                   "um remind me to call the bank about the new card on monday morning.", "Chrome", 497, 143),
        # --- day 6 is empty on purpose (breaks the streak)
        # --- 7 days ago
        pace_entry(at(7, 11, 0), "The meeting notes are ready. Can you review them before lunch?",
                   "the meeting notes are ready. can you review them before lunch?", "Slack", 421, 139),
        pace_entry(at(7, 15, 30), "Make sure the report includes the final numbers and the new chart.",
                   "basically make sure the report includes the final numbers and the new chart.", "Word", 478, 145),
        # --- 8 days ago
        pace_entry(at(8, 14, 10), "Let me know if that makes sense or if you want me to change it.",
                   "um let me know if that makes sense or if you want me to kind of change it.", "Slack", 452, 147),
        # --- 10 days ago
        pace_entry(at(10, 9, 15), "Please send the updated contract to legal today.",
                   "um please send the updated contract to legal today.", "Outlook", 396, 134),
        pace_entry(at(10, 17, 20), "I think the release is in good shape, but we should test the installer again.",
                   "i think the release is in good shape, but we should test the installer again.", "Code", 508, 152),
        # --- 11 days ago
        pace_entry(at(11, 20, 40), "Thanks for the quick call. I will send the notes tomorrow morning.",
                   "thanks for the quick call. um i will send the notes tomorrow morning.", "Teams", 433, 141),
        # --- 12 days ago
        pace_entry(at(12, 10, 5), "Can you book the conference room for the interview on Thursday?",
                   "um can you book the conference room for the interview on thursday?", "Chrome", 404, 136),
        pace_entry(at(12, 13, 25), "The new update looks great, and the team is happy with the result.",
                   "the new update looks great, and the team is happy with the result.", "Slack", 442, 149),
        # --- 13 days ago
        pace_entry(at(13, 9, 30), "I need to order more coffee for the office before the weekend.",
                   "um i need to order more coffee for the office before the weekend.", "Notepad", 427, 130),
        # --- older than the 14-day chart
        pace_entry(at(16, 11, 10), "We should update the onboarding guide with the new steps.",
                   "um we should update the onboarding guide with the new steps.", "Slack", 418, 144),
        pace_entry(at(21, 13, 0), "I want to make sure everything is ready for the launch next week.",
                   "i want to make sure everything is ready for the launch next week.", "Word", 461, 138),
    ]
    rows.sort(key=lambda row: row["ts"])
    (home / "history.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    print("seeded", home, len(rows), "entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
