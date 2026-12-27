"""Headless JSON bridge for the Electron desktop app.

The Electron main process starts this module (or the packaged
freeflow-core.exe) and talks to it over stdin/stdout, one JSON object per line.

  request  (Electron -> Python): {"id": 1, "cmd": "status", "args": {...}}
  response (Python -> Electron): {"id": 1, "ok": true, "result": {...}}
                                 {"id": 1, "ok": false, "error": "message"}
  event    (Python -> Electron): {"event": "state", "payload": {...}}

Nothing except protocol JSON is written to the protocol stream; stray prints
from libraries go to stderr.
"""

from __future__ import annotations

import json
import logging
import platform
import sys
import threading
import traceback
from typing import Any

log = logging.getLogger("freeflow.bridge")


def _hotkey_sig(cfg) -> tuple:
    return (cfg.hotkey, cfg.hands_free_hotkey, cfg.pause_hotkey, cfg.cancel_key, cfg.short_tap_ms, cfg.cancel_window_ms)


def _asr_sig(cfg) -> tuple:
    return (
        cfg.asr_provider, cfg.ws_url, cfg.ws_token, cfg.ws_connect_timeout_ms,
        cfg.ws_auth_timeout_ms, cfg.ws_commit_timeout_ms,
        cfg.model, cfg.device, cfg.compute_type, cfg.language, cfg.beam_size,
        cfg.vad_filter, cfg.partial_preview, cfg.use_dictionary_prompt,
    )


class Bridge:
    def __init__(self, preload: bool = True):
        from . import APP_NAME, __version__
        from .asr import LocalWhisperAsr, WebSocketAsr
        from .audio import AudioCapture, list_input_devices
        from .cleanup import TextCleaner
        from .config import Config, app_data_dir, config_path, load_config
        from .context import ContextCollector
        from .history import History
        from .hotkey import Action, HotkeyStateMachine, KeyboardHotkeyListener, parse_combo
        from .inject import TextInjector
        from .pipeline import DictationEngine

        self.APP_NAME = APP_NAME
        self.__version__ = __version__
        self._LocalWhisperAsr = LocalWhisperAsr
        self._WebSocketAsr = WebSocketAsr
        self._list_input_devices = list_input_devices
        self._parse_combo = parse_combo
        self._listener_cls = KeyboardHotkeyListener
        self._machine_cls = HotkeyStateMachine
        self._Config = Config
        self._Action = Action

        self.config = load_config()
        if not config_path().exists():
            try:
                self.config.save()
            except Exception:
                log.exception("Could not write the default config")

        self.collector = ContextCollector()
        self.cleaner = TextCleaner()
        self.injector = TextInjector()
        self.history = History(app_data_dir() / "history.jsonl", self.config.history_limit)

        self._local_asr = None
        self._local_key: tuple | None = None
        self._local_lock = threading.Lock()
        self._model_info: dict[str, Any] = {"state": "loading", "kind": "local", "model": self.config.model}
        self._preload_gen = 0
        self._preload_enabled = preload
        self._hotkeys_paused = False
        self._hotkeys_started = False
        self._hotkey_error = ""

        self.engine = DictationEngine(
            get_config=lambda: self.config,
            asr_factory=self._make_asr,
            cleaner=self.cleaner,
            injector=self.injector,
            context_provider=self.collector,
            history=self.history,
            on_event=self._on_engine_event,
            capture_factory=AudioCapture,
        )
        self.machine = self._make_machine(self.config)
        self.listener = self._listener_cls(self.machine, self._on_hotkey_action)
        self._protocol_out = None
        self._write_lock = threading.Lock()

    # -- protocol I/O -----------------------------------------------------
    def set_protocol_stream(self, stream) -> None:
        self._protocol_out = stream

    def emit(self, kind: str, payload: dict[str, Any] | None = None) -> None:
        self._write({"event": kind, "payload": payload or {}})

    def respond(self, request_id: Any, ok: bool, result: Any = None, error: str = "") -> None:
        if ok:
            self._write({"id": request_id, "ok": True, "result": result if result is not None else {}})
        else:
            self._write({"id": request_id, "ok": False, "error": error or "Unknown error"})

    def _write(self, message: dict[str, Any]) -> None:
        stream = self._protocol_out
        if stream is None:
            return
        line = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        with self._write_lock:
            try:
                stream.write(line + "\n")
                stream.flush()
            except Exception:
                # Electron closed the pipe; nothing useful can be done here.
                pass

    # -- services ---------------------------------------------------------
    def start_hotkeys(self) -> None:
        """Start the global hook. Call after set_protocol_stream so errors reach the host."""
        if self._hotkeys_started:
            return
        self._start_listener()

    def _start_listener(self) -> None:
        try:
            self.listener.start()
            self._hotkeys_started = True
            self._hotkey_error = ""
        except Exception as exc:
            log.exception("Hotkey listener failed to start")
            self._hotkeys_started = False
            self._hotkey_error = f"Global hotkey hook failed: {exc}"
            self.emit("hotkeys", {"ok": False, "message": self._hotkey_error})

    def _make_machine(self, cfg):
        return self._machine_cls(
            cfg.hotkey, cfg.hands_free_hotkey, cfg.cancel_key,
            short_tap_ms=cfg.short_tap_ms, cancel_window_ms=cfg.cancel_window_ms,
            pause_combo=cfg.pause_hotkey,
        )

    def _local_params(self, cfg) -> tuple:
        return (
            cfg.model, cfg.device, cfg.compute_type, cfg.language, cfg.beam_size,
            cfg.vad_filter, cfg.partial_preview, cfg.use_dictionary_prompt,
        )

    def _local_for(self, cfg):
        with self._local_lock:
            key = self._local_params(cfg)
            if self._local_asr is None or key != self._local_key:
                self._local_asr = self._LocalWhisperAsr(
                    model=cfg.model, device=cfg.device, compute_type=cfg.compute_type,
                    language=cfg.language, beam_size=cfg.beam_size, vad_filter=cfg.vad_filter,
                    partial_preview=cfg.partial_preview,
                    use_dictionary_prompt=cfg.use_dictionary_prompt,
                )
                self._local_key = key
            return self._local_asr

    def _make_asr(self, cfg):
        if cfg.asr_provider == "websocket":
            return self._WebSocketAsr(
                cfg.ws_url, cfg.ws_token, cfg.language,
                connect_timeout_ms=cfg.ws_connect_timeout_ms,
                auth_timeout_ms=cfg.ws_auth_timeout_ms,
                commit_timeout_ms=cfg.ws_commit_timeout_ms,
            )
        return self._local_for(cfg)

    def _on_engine_event(self, kind: str, payload: dict[str, Any]) -> None:
        self.emit(kind, payload)

    def _on_hotkey_action(self, action) -> None:
        try:
            if action.kind == self._Action.START:
                self.engine.start(hands_free=action.hands_free)
            elif action.kind == self._Action.LOCK:
                self.engine.mark_hands_free()
                self.emit("hands_free", {})
            elif action.kind == self._Action.COMMIT:
                self.engine.commit()
            elif action.kind == self._Action.CANCEL:
                self.engine.cancel()
            elif action.kind == self._Action.PAUSE:
                self.engine.toggle_pause()
        except Exception:
            log.exception("Hotkey handling failed")

    # -- model loading ----------------------------------------------------
    def _start_model_load(self) -> None:
        self._preload_gen += 1
        gen = self._preload_gen
        cfg = self.config.copy()
        if not self._preload_enabled:
            self._model_info = {"state": "ready", "kind": cfg.asr_provider, "model": cfg.model}
            self.emit("model", self._model_info)
            return
        if cfg.asr_provider == "websocket":
            self._model_info = {"state": "ready", "kind": "websocket"}
            self.emit("model", self._model_info)
            return
        self._model_info = {"state": "loading", "kind": "local", "model": cfg.model}
        self.emit("model", self._model_info)
        threading.Thread(target=self._preload_worker, args=(gen, cfg), name="freeflow-preload", daemon=True).start()

    def _preload_worker(self, gen: int, cfg) -> None:
        try:
            provider = self._local_for(cfg)
            provider.load()
            if gen != self._preload_gen:
                return
            self._model_info = {
                "state": "ready", "kind": "local", "model": cfg.model,
                "device": provider.device, "compute": provider.compute_type,
            }
            self.emit("model", self._model_info)
        except Exception as exc:
            if gen != self._preload_gen:
                return
            self._model_info = {"state": "error", "kind": "local", "model": cfg.model, "message": str(exc)}
            log.error("Speech model failed to load: %s", exc)
            self.emit("model", self._model_info)

    # -- status -----------------------------------------------------------
    def _status(self) -> dict[str, Any]:
        return {
            "version": self.__version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "config": self.config.to_dict(),
            "state": self.engine.state.value,
            "paused": self.engine.paused,
            "model": dict(self._model_info),
            "hotkeys_paused": self._hotkeys_paused,
            "hotkeys_started": self._hotkeys_started,
            "hotkey_error": self._hotkey_error,
            "session": self._session_summary(),
        }

    def _session_summary(self) -> dict[str, Any]:
        session = getattr(self.engine, "_session", None)
        if session is None:
            return {}
        return {"hands_free": bool(session.hands_free), "app": session.context.app_name if session.context else ""}

    # -- requests ---------------------------------------------------------
    def handle(self, request: dict[str, Any]) -> None:
        request_id = request.get("id")
        cmd = request.get("cmd")
        args = request.get("args") or {}
        if not isinstance(args, dict):
            self.respond(request_id, False, error="args must be an object")
            return
        handler = getattr(self, "_cmd_" + str(cmd).replace(".", "_"), None)
        if handler is None:
            self.respond(request_id, False, error=f"Unknown command: {cmd}")
            return
        try:
            result = handler(args)
            self.respond(request_id, True, result)
        except Exception as exc:
            log.error("Command %s failed: %s\n%s", cmd, exc, traceback.format_exc())
            self.respond(request_id, False, error=str(exc) or exc.__class__.__name__)

    def _cmd_ping(self, args) -> dict:
        return {"pong": True, "version": self.__version__, "app": self.APP_NAME}

    def _cmd_status(self, args) -> dict:
        return self._status()

    def _cmd_config_update(self, args) -> dict:
        raw = args.get("config")
        if not isinstance(raw, dict):
            raise ValueError("config must be an object")
        new_cfg = self._Config.from_dict(raw)
        new_cfg.normalize()
        push = self._parse_combo(new_cfg.hotkey)
        hand = self._parse_combo(new_cfg.hands_free_hotkey)
        cancel = self._parse_combo(new_cfg.cancel_key)
        pause_raw = (new_cfg.pause_hotkey or "").strip()
        pause = self._parse_combo(pause_raw) if pause_raw else frozenset()
        if not push:
            raise ValueError("Push-to-talk keybind is empty.")
        if not hand:
            raise ValueError("Hands-free keybind is empty.")
        if push == hand:
            raise ValueError("Push-to-talk and hands-free keybinds must be different.")
        if pause and (pause == push or pause == hand):
            raise ValueError("Pause shortcut must be different from push-to-talk and hands-free.")
        if len(cancel) != 1:
            raise ValueError("Cancel key must be one key (for example esc or F8).")
        if new_cfg.asr_provider == "websocket" and not new_cfg.ws_url.strip():
            raise ValueError("WebSocket URL is required for Remote ASR.")
        return self._apply_config(new_cfg)

    def _apply_config(self, new_cfg) -> dict:
        old = self.config
        hotkeys_changed = _hotkey_sig(old) != _hotkey_sig(new_cfg)
        asr_changed = _asr_sig(old) != _asr_sig(new_cfg)

        if hotkeys_changed or asr_changed:
            self.engine.cancel()
        new_cfg.save()
        self.config = new_cfg
        self.history.limit = new_cfg.history_limit

        if hotkeys_changed:
            try:
                self.listener.stop()
            except Exception:
                log.exception("Could not stop the old hotkey listener")
            self.machine = self._make_machine(new_cfg)
            self.listener = self._listener_cls(self.machine, self._on_hotkey_action)
            self._hotkeys_started = False
            try:
                self.listener.start()
                self._hotkeys_started = True
                self._hotkey_error = ""
                if self._hotkeys_paused:
                    self.listener.pause()
            except Exception as exc:
                log.exception("Could not restart hotkeys")
                self._hotkeys_started = False
                self._hotkey_error = f"Global hotkey hook failed: {exc}"
                self.emit("hotkeys", {"ok": False, "message": self._hotkey_error})

        if asr_changed:
            self.engine.shutdown()
            with self._local_lock:
                old_local = self._local_asr
                self._local_asr = None
                self._local_key = None
            if old_local is not None:
                try:
                    old_local.close()
                except Exception:
                    pass
            self._start_model_load()

        self.emit("config", new_cfg.to_dict())
        return {
            "config": new_cfg.to_dict(), "hotkeys_changed": hotkeys_changed,
            "asr_changed": asr_changed, "hotkey_error": self._hotkey_error,
        }

    def _cmd_devices_list(self, args) -> dict:
        return {"devices": self._list_input_devices()}

    def _cmd_history_list(self, args) -> dict:
        try:
            limit = int(args.get("limit", 500))
        except (TypeError, ValueError):
            limit = 500
        limit = max(0, min(5000, limit))
        return {"entries": self.history.recent(limit)}

    def _cmd_history_clear(self, args) -> dict:
        self.history.clear()
        self.emit("history", {"cleared": True})
        return {"cleared": True}

    def _cmd_insights_get(self, args) -> dict:
        from .insights import build_insights

        cfg = self.config
        test = cfg.speed_test if isinstance(cfg.speed_test, dict) else {}
        return build_insights(
            self.history.recent(5000), dictionary=cfg.dictionary,
            typing_wpm=cfg.typing_wpm, typing_test_at=int(test.get("taken_at") or 0),
        )

    def _cmd_speedtest_info(self, args) -> dict:
        from .insights import TYPING_WPM
        from .speedtest import (
            MAX_TYPING_WPM, MAX_VOICE_WPM, MIN_ACCURACY, MIN_TYPING_MS, MIN_VOICE_MS,
            PASSAGES, TYPING_WPM_MAX, TYPING_WPM_MIN,
        )

        return {
            "passages": [dict(p) for p in PASSAGES],
            "limits": {
                "min_typing_ms": MIN_TYPING_MS, "max_typing_wpm": MAX_TYPING_WPM,
                "min_voice_ms": MIN_VOICE_MS, "max_voice_wpm": MAX_VOICE_WPM,
                "min_accuracy": MIN_ACCURACY, "typing_wpm_min": TYPING_WPM_MIN,
                "typing_wpm_max": TYPING_WPM_MAX,
            },
            "default_typing_wpm": TYPING_WPM,
        }

    def _cmd_speedtest_score(self, args) -> dict:
        from .speedtest import evaluate

        return evaluate(
            passage_id=str(args.get("passage_id") or ""),
            typed_text=str(args.get("typed_text") or ""),
            typed_ms=args.get("typed_ms") or 0,
            spoken_text=args.get("spoken_text"),
            spoken_ms=args.get("spoken_ms") or 0,
            insert_ms=args.get("insert_ms") or 0,
        )

    def _cmd_speedtest_save(self, args) -> dict:
        import time
        from .speedtest import build_record

        last = self.config.speed_test if isinstance(self.config.speed_test, dict) else {}
        record = build_record(
            passage_id=str(args.get("passage_id") or ""),
            typed_text=str(args.get("typed_text") or ""),
            typed_ms=args.get("typed_ms") or 0,
            spoken_text=args.get("spoken_text"),
            spoken_ms=args.get("spoken_ms") or 0,
            insert_ms=args.get("insert_ms") or 0,
            taken_at=int(time.time()),
            attempt=int(last.get("attempt") or 0) + 1,
        )
        new_cfg = self.config.copy()
        new_cfg.speed_test = record
        new_cfg.typing_wpm = int(record["typing"]["wpm"])
        self._apply_config(new_cfg)
        return {"speed_test": record, "config": new_cfg.to_dict(), "typing_wpm": new_cfg.typing_wpm}

    def _cmd_speedtest_phase(self, args) -> dict:
        """Tell the engine when the fair speed test is in its dictation round.

        During that round the next dictation is not saved to History, so test
        text never changes real pace, streaks or Time saved.
        """
        active = str(args.get("phase") or "idle") == "dictating"
        self.engine.set_suppress_history(active)
        return {"phase": "dictating" if active else "idle"}

    def _cmd_text_insert(self, args) -> dict:
        text = str(args.get("text") or "")
        if not text.strip():
            raise ValueError("No text to insert.")
        if len(text) > 200000:
            raise ValueError("Text is too long to insert.")
        cfg = self.config
        terms = [str(v).strip() for v in cfg.dictionary.values() if str(v).strip()]
        context = self.collector.snapshot(terms)
        from .config import app_rule_for

        rule = app_rule_for(cfg, context.app_name)
        method = rule.get("insert_method") or cfg.insert_method
        result = self.injector.insert(
            text, context, method=method, restore=cfg.restore_clipboard,
            paste_delay_ms=cfg.paste_delay_ms, restore_delay_ms=cfg.restore_delay_ms,
        )
        return {"ok": bool(result.ok), "method": result.method, "message": result.message}

    def _cmd_audio_test(self, args) -> dict:
        from .audio import test_microphone

        try:
            seconds = float(args.get("seconds", 1.0) or 1.0)
        except (TypeError, ValueError):
            seconds = 1.0
        return test_microphone(self.config.input_device, seconds=seconds)

    def _cmd_engine_pause_toggle(self, args) -> dict:
        paused = self.engine.toggle_pause()
        return {"ok": paused is not None, "paused": bool(paused)}

    def _cmd_data_export(self, args) -> dict:
        import time

        return {
            "app": self.APP_NAME, "version": self.__version__, "exported_at": int(time.time()),
            "config": self.config.to_dict(), "history": self.history.recent(5000),
        }

    def _cmd_data_restore(self, args) -> dict:
        data = args.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("config"), dict):
            raise ValueError("Backup is missing settings.")
        if data.get("app") != self.APP_NAME or not data["config"]:
            raise ValueError("Choose a FreeFlow backup with settings.")
        entries = data.get("history")
        if not isinstance(entries, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("text"), str) or not row["text"]
            for row in entries
        ):
            raise ValueError("Backup history is missing or invalid. Nothing was restored.")
        # Validate text before changing settings, including escaped lone surrogates.
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        new_cfg = self._Config.from_dict(data["config"])
        new_cfg.normalize()
        # Storage is oldest first. Reverse native exports for ties, then sort
        # stably to support legacy backups already arranged oldest first.
        def timestamp(row):
            value = int(row.get("ts") or 0)
            if not 0 <= value <= 253402300799:  # Last second of year 9999
                raise ValueError("Invalid backup timestamp.")
            return value

        ordered = sorted(reversed(entries), key=timestamp)
        result = self._apply_config(new_cfg)
        count = self.history.replace(ordered)
        self.emit("history", {"restored": True, "count": count})
        return {"restored": True, "config": result["config"], "history_count": count}

    def _cmd_engine_start(self, args) -> dict:
        started = self.engine.start(hands_free=bool(args.get("hands_free", True)))
        return {"started": bool(started), "state": self.engine.state.value}

    def _cmd_engine_commit(self, args) -> dict:
        committed = self.engine.commit()
        return {"committed": bool(committed), "state": self.engine.state.value}

    def _cmd_engine_cancel(self, args) -> dict:
        cancelled = self.engine.cancel()
        return {"cancelled": bool(cancelled), "state": self.engine.state.value}

    def _cmd_engine_toggle(self, args) -> dict:
        state = self.engine.state.value
        if state == "idle":
            started = self.engine.start(hands_free=bool(args.get("hands_free", True)))
            return {"action": "start", "started": bool(started), "state": self.engine.state.value}
        if state == "recording":
            committed = self.engine.commit()
            return {"action": "commit", "committed": bool(committed), "state": self.engine.state.value}
        cancelled = self.engine.cancel()
        return {"action": "cancel", "cancelled": bool(cancelled), "state": self.engine.state.value}

    def _cmd_hotkeys_pause(self, args) -> dict:
        self._hotkeys_paused = True
        try:
            self.listener.pause()
        except Exception:
            log.exception("Could not pause hotkeys")
        return {"paused": True}

    def _cmd_hotkeys_resume(self, args) -> dict:
        self._hotkeys_paused = False
        try:
            self.listener.resume()
        except Exception:
            log.exception("Could not resume hotkeys")
        return {"paused": False}

    def _cmd_shutdown(self, args) -> dict:
        return {"closing": True}

    # -- lifecycle --------------------------------------------------------
    def close(self) -> None:
        try:
            self.engine.shutdown()
        except Exception:
            pass
        try:
            if self._hotkeys_started:
                self.listener.stop()
        except Exception:
            pass
        with self._local_lock:
            local = self._local_asr
            self._local_asr = None
        if local is not None:
            try:
                local.close()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    preload = "--no-preload" not in argv
    start_hotkeys = "--no-hotkeys" not in argv

    from .cli import setup_logging

    setup_logging(console=False)

    # Keep the real stdout for protocol JSON only.
    proto = sys.stdout
    try:
        proto.reconfigure(encoding="utf-8", newline="\n")
    except Exception:
        pass
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.stdout = sys.stderr

    bridge = Bridge(preload=preload)
    bridge.set_protocol_stream(proto)
    if start_hotkeys:
        bridge.start_hotkeys()
    if preload:
        bridge._start_model_load()
    else:
        bridge._model_info = {"state": "ready", "kind": "local", "model": bridge.config.model}
    bridge.emit("ready", bridge._status())
    log.info("Bridge started (preload=%s, hotkeys=%s)", preload, start_hotkeys)

    try:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except Exception as exc:
                bridge.emit("protocol_error", {"message": f"Invalid JSON from host: {exc}"})
                continue
            if not isinstance(request, dict):
                continue
            bridge.handle(request)
            if request.get("cmd") == "shutdown":
                break
    except KeyboardInterrupt:
        pass
    finally:
        bridge.close()
        log.info("Bridge stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
