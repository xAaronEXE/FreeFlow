"""Integration tests for the JSON bridge used by the Electron desktop app."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class BridgeProcess:
    def __init__(self, home: str):
        env = dict(os.environ)
        env["FREEFLOW_HOME"] = home
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "freeflow.bridge", "--no-preload", "--no-hotkeys"],
            cwd=str(ROOT), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        )
        self.lines: queue.Queue = queue.Queue()
        self.events: list[dict] = []
        self.responses: dict = {}
        self._next = 0
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()
        self.ready = self.wait_event("ready")

    def _reader(self):
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self.lines.put({"_bad": line})
                continue
            self.lines.put(msg)

    def _pump(self, timeout: float = 0.1) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self.lines.get(timeout=timeout))
                timeout = 0.01
            except queue.Empty:
                break
        for msg in out:
            if "_bad" in msg:
                raise AssertionError(f"Non-JSON output on protocol stream: {msg['_bad']!r}")
            if "event" in msg:
                self.events.append(msg)
            elif "id" in msg:
                self.responses[msg["id"]] = msg
        return out

    def wait_event(self, name: str, timeout: float = 30.0) -> dict:
        deadline = __import__("time").time() + timeout
        while True:
            for ev in self.events:
                if ev["event"] == name:
                    return ev
            if __import__("time").time() > deadline:
                raise TimeoutError(f"Event {name} not received; got {[e['event'] for e in self.events]}")
            self._pump(0.1)

    def request(self, cmd: str, args: dict | None = None, timeout: float = 20.0) -> dict:
        self._next += 1
        rid = self._next
        msg = {"id": rid, "cmd": cmd, "args": args or {}}
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        deadline = __import__("time").time() + timeout
        while rid not in self.responses:
            if __import__("time").time() > deadline:
                raise TimeoutError(f"No response for {cmd}")
            self._pump(0.1)
        return self.responses.pop(rid)

    def close(self):
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.bridge = BridgeProcess(self.home)

    def tearDown(self):
        self.bridge.close()
        self.tmp.cleanup()

    def test_ready_event_and_ping(self):
        ready = self.bridge.ready["payload"]
        self.assertEqual(ready["state"], "idle")
        self.assertEqual(ready["config"]["model"], "base.en")
        self.assertEqual(ready["config"]["hotkey"], "ctrl+alt")
        self.assertIn("hotkey_error", ready)
        self.assertEqual(ready["hotkey_error"], "")
        self.assertFalse(ready["hotkeys_started"])
        res = self.bridge.request("ping")
        self.assertTrue(res["ok"])
        self.assertTrue(res["result"]["pong"])

    def test_status_and_config_file_written(self):
        res = self.bridge.request("status")
        self.assertTrue(res["ok"])
        self.assertEqual(res["result"]["state"], "idle")
        self.assertIn("hands_free_hotkey", res["result"]["config"])
        cfg_file = Path(self.home) / "config.json"
        self.assertTrue(cfg_file.exists())

    def test_config_update_persists_dictionary_and_snippets(self):
        status = self.bridge.request("status")["result"]
        cfg = status["config"]
        cfg["dictionary"] = {"free flow": "FreeFlow"}
        cfg["snippets"] = {"my sign": "Best regards,\nAlex"}
        cfg["hotkey"] = "ctrl+shift"
        cfg["hands_free_hotkey"] = "ctrl+shift+space"
        cfg["cancel_key"] = "f8"
        res = self.bridge.request("config.update", {"config": cfg})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["result"]["hotkeys_changed"])
        self.assertIn("hotkey_error", res["result"])
        self.assertEqual(res["result"]["config"]["dictionary"], {"free flow": "FreeFlow"})
        saved = json.loads((Path(self.home) / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["hotkey"], "ctrl+shift")
        self.assertEqual(saved["cancel_key"], "f8")
        self.assertEqual(saved["snippets"]["my sign"], "Best regards,\nAlex")
        # A config event is broadcast for other windows.
        cfg_events = [e for e in self.bridge.events if e["event"] == "config"]
        self.assertTrue(cfg_events)
        self.assertEqual(cfg_events[-1]["payload"]["hotkey"], "ctrl+shift")

    def test_config_update_rejects_same_hotkeys(self):
        cfg = self.bridge.request("status")["result"]["config"]
        cfg["hotkey"] = "ctrl+alt"
        cfg["hands_free_hotkey"] = "ctrl+alt"
        res = self.bridge.request("config.update", {"config": cfg})
        self.assertFalse(res["ok"])
        self.assertIn("different", res["error"])
        # The old config stays active.
        self.assertEqual(self.bridge.request("status")["result"]["config"]["hands_free_hotkey"], "ctrl+alt+space")

    def test_config_update_rejects_bad_cancel_key_and_missing_ws_url(self):
        cfg = self.bridge.request("status")["result"]["config"]
        cfg["cancel_key"] = "ctrl+f8"
        res = self.bridge.request("config.update", {"config": cfg})
        self.assertFalse(res["ok"])
        self.assertIn("one key", res["error"])
        cfg = self.bridge.request("status")["result"]["config"]
        cfg["asr_provider"] = "websocket"
        cfg["ws_url"] = ""
        res = self.bridge.request("config.update", {"config": cfg})
        self.assertFalse(res["ok"])
        self.assertIn("WebSocket URL", res["error"])

    def test_asr_change_emits_model_event_and_returns_ready(self):
        cfg = self.bridge.request("status")["result"]["config"]
        cfg["asr_provider"] = "websocket"
        cfg["ws_url"] = "ws://127.0.0.1:8765/v1/dictation"
        res = self.bridge.request("config.update", {"config": cfg})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["result"]["asr_changed"])
        ev = self.bridge.wait_event("model")
        self.assertEqual(ev["payload"]["state"], "ready")
        self.assertEqual(ev["payload"]["kind"], "websocket")

    def test_hotkeys_pause_and_resume(self):
        res = self.bridge.request("hotkeys.pause")
        self.assertTrue(res["ok"])
        self.assertTrue(self.bridge.request("status")["result"]["hotkeys_paused"])
        res = self.bridge.request("hotkeys.resume")
        self.assertTrue(res["ok"])
        self.assertFalse(self.bridge.request("status")["result"]["hotkeys_paused"])

    def test_history_list_clear_and_event(self):
        hist = Path(self.home) / "history.jsonl"
        hist.write_text(
            json.dumps({"ts": 1, "text": "first", "raw": "first", "app": "Notepad", "latency_ms": 10, "ok": True}) + "\n"
            + json.dumps({"ts": 2, "text": "second", "raw": "second", "app": "Notepad", "latency_ms": 20, "ok": True}) + "\n",
            encoding="utf-8",
        )
        res = self.bridge.request("history.list", {"limit": 10})
        self.assertTrue(res["ok"])
        self.assertEqual([e["text"] for e in res["result"]["entries"]], ["second", "first"])
        res = self.bridge.request("history.clear")
        self.assertTrue(res["ok"])
        self.assertFalse(hist.exists())
        self.assertEqual(self.bridge.request("history.list")["result"]["entries"], [])
        self.bridge.wait_event("history")

    def test_insights_get_summarizes_saved_history(self):
        hist = Path(self.home) / "history.jsonl"
        now = int(time.time())
        rows = [
            {"ts": now - 120, "text": "Thanks for the quick update", "raw": "thanks for the quick update",
             "app": "Outlook", "latency_ms": 250, "ok": True, "duration_ms": 3000, "wpm": 100},
            {"ts": now - 60, "text": "Please send the notes to the team today",
             "raw": "um please send the notes to the team today", "app": "Slack", "latency_ms": 300,
             "ok": True, "duration_ms": 4000, "wpm": 120},
        ]
        hist.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        res = self.bridge.request("insights.get")
        self.assertTrue(res["ok"], res)
        data = res["result"]
        self.assertTrue(data["has_data"])
        self.assertEqual(data["totals"]["dictations"], 2)
        self.assertEqual(data["totals"]["words"], 13)
        self.assertEqual(data["pace"]["sessions_timed"], 2)
        self.assertEqual(data["pace"]["avg_wpm"], 111)  # 13 words in 7 s
        self.assertEqual(data["pace"]["wpm_history"][-1]["app"], "Slack")
        self.assertEqual(data["activity"]["top_apps"][0]["app"], "Slack")
        self.assertIn("You dictate", data["profile"]["summary"])
        self.assertTrue(data["profile"]["traits"])

    def test_cancel_when_idle_and_unknown_command(self):
        res = self.bridge.request("engine.cancel")
        self.assertTrue(res["ok"])
        self.assertFalse(res["result"]["cancelled"])
        res = self.bridge.request("nope.command")
        self.assertFalse(res["ok"])
        self.assertIn("Unknown command", res["error"])

    def test_devices_list(self):
        res = self.bridge.request("devices.list")
        self.assertTrue(res["ok"])
        self.assertIsInstance(res["result"]["devices"], list)

    def test_shutdown_command(self):
        res = self.bridge.request("shutdown")
        self.assertTrue(res["ok"])
        self.assertTrue(res["result"]["closing"])
        self.bridge.proc.wait(timeout=8)
        self.assertEqual(self.bridge.proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
