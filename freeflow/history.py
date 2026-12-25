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

    def add(self, text: str, raw: str = "", app: str = "", latency_ms: int = 0, ok: bool = True) -> None:
        if self.limit <= 0:
            return
        entry = {
            "ts": int(time.time()),
            "text": text,
            "raw": raw,
            "app": app,
            "latency_ms": int(latency_ms),
            "ok": bool(ok),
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

    def clear(self) -> None:
        with self._lock:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
