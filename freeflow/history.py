"""Local dictation history. Text stays on this computer."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


class History:
    def __init__(self, path: Path, limit: int = 500):
        self.path = Path(path)
        self.limit = max(0, limit)
        self._lock = threading.Lock()

    def _read_all(self) -> list[dict[str, Any]]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except (FileNotFoundError, OSError):
            return []
        items = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                items.append(entry)
        return items

    def add(self, text: str, raw: str = "", app: str = "", latency_ms: int = 0, ok: bool = True,
            duration_ms: int = 0, words: int | None = None, wpm: int = 0, lang: str = "") -> None:
        if self.limit <= 0:
            return
        entry = {
            "ts": int(time.time()),
            "text": text,
            "raw": raw,
            "app": app,
            "latency_ms": int(latency_ms),
            "ok": bool(ok),
            # Speaking time from hotkey press to release, with pace for Insights.
            # Older entries do not have these keys; Insights handles that.
            "duration_ms": max(0, int(duration_ms or 0)),
            "words": int(words) if words is not None else len(str(text or "").split()),
            "wpm": max(0, int(wpm or 0)),
            "lang": str(lang or ""),
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            items = self._read_all()
            items.append(entry)
            if len(items) > self.limit:
                items = items[-self.limit:]
            tmp = self.path.with_suffix(".jsonl.tmp")
            tmp.write_text(
                "\n".join(json.dumps(i, ensure_ascii=False) for i in items) + "\n",
                encoding="utf-8",
            )
            tmp.replace(self.path)

    def recent(self, count: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = self._read_all()
        return list(reversed(items[-max(0, int(count)):])) if count > 0 else []

    def replace(self, entries: list[dict[str, Any]]) -> int:
        """Replace the saved history with restored entries. Returns the count kept."""
        clean: list[dict[str, Any]] = []
        for raw in entries if isinstance(entries, list) else []:
            if not isinstance(raw, dict):
                continue
            text = str(raw.get("text") or "")
            if not text:
                continue
            try:
                ts = int(raw.get("ts") or 0)
            except (TypeError, ValueError):
                ts = 0
            try:
                latency_ms = max(0, int(raw.get("latency_ms") or 0))
            except (TypeError, ValueError):
                latency_ms = 0
            try:
                duration_ms = max(0, int(raw.get("duration_ms") or 0))
            except (TypeError, ValueError):
                duration_ms = 0
            words = raw.get("words")
            try:
                words = int(words) if words is not None else len(text.split())
            except (TypeError, ValueError):
                words = len(text.split())
            try:
                wpm = max(0, int(raw.get("wpm") or 0))
            except (TypeError, ValueError):
                wpm = 0
            clean.append({
                "ts": ts, "text": text, "raw": str(raw.get("raw") or ""),
                "app": str(raw.get("app") or ""), "latency_ms": latency_ms,
                "ok": raw.get("ok", True) is not False, "duration_ms": duration_ms,
                "words": words, "wpm": wpm, "lang": str(raw.get("lang") or ""),
            })
        if self.limit > 0:
            clean = clean[-self.limit:]
        else:
            clean = []
        with self._lock:
            if not clean:
                try:
                    self.path.unlink()
                except FileNotFoundError:
                    pass
                return 0
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".jsonl.tmp")
            tmp.write_text("\n".join(json.dumps(i, ensure_ascii=False) for i in clean) + "\n", encoding="utf-8")
            tmp.replace(self.path)
        return len(clean)

    def clear(self) -> None:
        with self._lock:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
