"""Seed a temporary FREEFLOW_HOME with sample data for Electron UI smoke screenshots."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    home = Path(sys.argv[1])
    home.mkdir(parents=True, exist_ok=True)
    config = {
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
    now = int(time.time())
    entries = [
        (now - 120, "Let’s meet at 7pm and send the notes to the team.", "Slack", 412, True),
        (now - 420, "Remind me to follow up with Priya about the Kubernetes migration on Friday.", "Notepad", 587, True),
        (now - 3600 * 2, "Hi Alex, thanks for sending the draft. I will add my comments before Thursday.", "Outlook", 503, True),
        (now - 3600 * 5, "The release build passed all checks, so we can ship version 0.2 this afternoon.", "Code", 476, True),
        (now - 3600 * 26, "Book a table for four people at eight o’clock on Saturday.", "Chrome", 638, True),
        (now - 3600 * 30, "FreeFlow keeps every transcript on this computer.", "Notepad", 455, False),
    ]
    lines = []
    # History.add appends new entries at the end, so seed oldest first.
    for ts, text, app, latency, ok in reversed(entries):
        lines.append(json.dumps({
            "ts": ts, "text": text, "raw": text, "app": app, "latency_ms": latency, "ok": ok,
        }, ensure_ascii=False))
    (home / "history.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("seeded", home)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
