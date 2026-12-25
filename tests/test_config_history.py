import os
import tempfile
import unittest
from pathlib import Path

from freeflow.config import (
    Config,
    dictionary_to_lines,
    lines_to_dictionary,
    lines_to_snippets,
    load_config,
    snippets_to_lines,
)
from freeflow.history import History


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = Config()
        cfg.normalize()
        self.assertEqual(cfg.asr_provider, "local")
        self.assertEqual(cfg.model, "base.en")
        self.assertEqual(cfg.hotkey, "ctrl+alt")
        self.assertFalse(cfg.llm_enabled)
        self.assertEqual(cfg.sample_rate, 16000)

    def test_from_dict_ignores_unknown_and_clamps(self):
        cfg = Config.from_dict({
            "model": "small.en",
            "unknown_key": 123,
            "short_tap_ms": 5,
            "beam_size": 99,
            "asr_provider": "magic",
            "insert_method": "telepathy",
            "dictionary": {"a": "b"},
            "history_limit": -4,
        })
        self.assertEqual(cfg.model, "small.en")
        self.assertEqual(cfg.short_tap_ms, 150)
        self.assertEqual(cfg.beam_size, 5)
        self.assertEqual(cfg.asr_provider, "local")
        self.assertEqual(cfg.insert_method, "auto")
        self.assertEqual(cfg.dictionary, {"a": "b"})
        self.assertEqual(cfg.history_limit, 0)

    def test_load_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp) / "nope.json")
            self.assertEqual(cfg.model, "base.en")

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = Config()
            cfg.hotkey = "ctrl+shift"
            cfg.dictionary = {"kubenetes": "Kubernetes"}
            cfg.snippets = {"sig": "Best,\nAlex"}
            cfg.llm_api_key = "secret"
            cfg.save(path)
            loaded = load_config(path)
            self.assertEqual(loaded.hotkey, "ctrl+shift")
            self.assertEqual(loaded.dictionary, {"kubenetes": "Kubernetes"})
            self.assertEqual(loaded.snippets, {"sig": "Best,\nAlex"})
            self.assertEqual(loaded.llm_api_key, "secret")

    def test_app_data_dir_respects_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("FREEFLOW_HOME")
            os.environ["FREEFLOW_HOME"] = tmp
            try:
                cfg = Config()
                saved = cfg.save()
                self.assertEqual(saved.parent, Path(tmp))
                self.assertEqual(load_config().model, "base.en")
            finally:
                if old is None:
                    os.environ.pop("FREEFLOW_HOME", None)
                else:
                    os.environ["FREEFLOW_HOME"] = old

    def test_dictionary_lines_roundtrip(self):
        d = {"Kubernetes": "Kubernetes", "kubenetes": "Kubernetes", "jane doe": "Jane Doe"}
        text = dictionary_to_lines(d)
        self.assertIn("Kubernetes", text.splitlines())
        self.assertIn("kubenetes => Kubernetes", text.splitlines())
        self.assertEqual(lines_to_dictionary(text), d)
        self.assertEqual(lines_to_dictionary("# comment\n\n"), {})

    def test_snippet_lines_roundtrip(self):
        s = {"my email signature": "Best,\nAlex", "intro": "Hi team,"}
        text = snippets_to_lines(s)
        self.assertIn("my email signature => Best,\\nAlex", text.splitlines())
        self.assertEqual(lines_to_snippets(text), s)
        # lines without => are ignored
        self.assertEqual(lines_to_snippets("just some text\nx => y"), {"x": "y"})


class HistoryTests(unittest.TestCase):
    def test_add_recent_limit_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            h = History(path, limit=3)
            for i in range(5):
                h.add(f"text {i}", raw=f"raw {i}", app="app", latency_ms=i, ok=True)
            recent = h.recent(10)
            self.assertEqual([e["text"] for e in recent], ["text 4", "text 3", "text 2"])
            self.assertEqual(recent[0]["latency_ms"], 4)
            self.assertEqual(len(h.recent(2)), 2)
            self.assertEqual(h.recent(0), [])
            h.clear()
            self.assertEqual(h.recent(), [])

    def test_disabled_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = History(Path(tmp) / "history.jsonl", limit=0)
            h.add("x")
            self.assertEqual(h.recent(), [])

    def test_corrupt_lines_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            path.write_text('not json\n{"ts": 1, "text": "ok"}\n', encoding="utf-8")
            h = History(path, limit=10)
            self.assertEqual([e["text"] for e in h.recent()], ["ok"])

    def test_timing_fields_are_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = History(Path(tmp) / "history.jsonl", limit=10)
            h.add("one two three", duration_ms=2000, wpm=90)
            h.add("four five", duration_ms=3000, words=5, wpm=100)
            recent = h.recent()
            self.assertEqual(recent[0]["text"], "four five")
            self.assertEqual(recent[0]["words"], 5)      # explicit count is kept
            self.assertEqual(recent[0]["wpm"], 100)
            self.assertEqual(recent[0]["duration_ms"], 3000)
            self.assertEqual(recent[1]["words"], 3)      # count comes from the text
            self.assertEqual(recent[1]["duration_ms"], 2000)
            self.assertEqual(recent[1]["wpm"], 90)
            # Old callers without timing still get safe defaults.
            h.add("six seven")
            newest = h.recent()[0]
            self.assertEqual(newest["duration_ms"], 0)
            self.assertEqual(newest["words"], 2)
            self.assertEqual(newest["wpm"], 0)


if __name__ == "__main__":
    unittest.main()
