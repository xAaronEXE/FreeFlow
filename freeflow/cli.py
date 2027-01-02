"""Command line entry points: transcribe a file, diagnose, fake server, and a hint for the desktop app."""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import platform
import sys
import time
import wave
from pathlib import Path

from . import APP_NAME, __version__
from .config import app_data_dir, config_path, load_config

log = logging.getLogger("freeflow.cli")


def setup_logging(console: bool = False, verbose: bool = False) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        log_dir = app_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        target = str(log_dir / "freeflow.log")
        if not any(isinstance(h, logging.handlers.RotatingFileHandler) and h.baseFilename == target
                   for h in root.handlers):
            handler = logging.handlers.RotatingFileHandler(target, maxBytes=1_000_000, backupCount=3,
                                                           encoding="utf-8")
            handler.setFormatter(fmt)
            handler.setLevel(logging.INFO)
            root.addHandler(handler)
    except Exception:
        pass
    if console and not any(type(h) is logging.StreamHandler for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(fmt)
        handler.setLevel(logging.INFO if verbose else logging.WARNING)
        root.addHandler(handler)
    # Keep third-party loggers quiet.
    for noisy in ("websockets", "faster_whisper", "httpx", "httpcore", "huggingface_hub", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def cmd_run(_args) -> int:
    print("FreeFlow's desktop app is Electron-based.")
    print("Start it with run.cmd, the Start Menu shortcut, or FreeFlow.exe in the installed app.")
    print("Python CLI tools: transcribe FILE, diagnose, fake-server.")
    return 0


def cmd_transcribe(args) -> int:
    setup_logging(console=bool(args.verbose), verbose=bool(args.verbose))
    from .asr import LocalWhisperAsr
    from .audio import load_wav_file
    from .cleanup import TextCleaner
    from .models import AsrError, Context

    cfg = load_config()
    if args.model:
        cfg.model = args.model
    if args.language is not None:
        cfg.language = args.language
    if args.device:
        cfg.device = args.device
    cfg.partial_preview = False
    cfg.normalize()
    try:
        audio = load_wav_file(args.file)
    except Exception as exc:
        print(f"Could not read audio: {exc}", file=sys.stderr)
        return 2
    if audio.size == 0:
        print("Audio file is empty.", file=sys.stderr)
        return 2
    provider = LocalWhisperAsr(
        model=cfg.model, device=cfg.device, compute_type=cfg.compute_type,
        language=cfg.language, beam_size=cfg.beam_size, vad_filter=cfg.vad_filter,
        partial_preview=False, use_dictionary_prompt=False,
    )
    t0 = time.perf_counter()
    try:
        transcript = provider.finish(audio)
    except AsrError as exc:
        print(f"Transcription failed: {exc}", file=sys.stderr)
        return 1
    asr_s = time.perf_counter() - t0
    raw = transcript.text.strip()
    with wave.open(args.file, "rb") as w:
        duration = w.getnframes() / float(w.getframerate())
    if args.raw or not cfg.cleanup_enabled:
        text = raw
    else:
        text = TextCleaner().clean(raw, cfg, Context())
    if args.json:
        import json

        print(json.dumps({
            "text": text, "raw": raw, "language": transcript.detected_language,
            "duration_s": round(duration, 2), "asr_s": round(asr_s, 3),
            "model": cfg.model, "device": provider.device,
        }, ensure_ascii=False))
    else:
        print(text)
        if args.show_raw and raw != text:
            print(f"\n[raw] {raw}", file=sys.stderr)
    if args.verbose:
        print(f"[{len(audio)/16000:.2f}s audio, ASR {asr_s:.2f}s, {provider.device}/{provider.compute_type}]",
              file=sys.stderr)
    return 0


def cmd_diagnose(args) -> int:
    setup_logging(console=False)
    from .asr import LocalWhisperAsr
    from .audio import AudioCapture, list_input_devices
    from .hotkey import format_combo, parse_combo, HotkeyStateMachine, KeyboardHotkeyListener
    from .inject import clipboard_accessible, IS_WINDOWS

    print(f"{APP_NAME} {__version__}")
    print(f"Python {platform.python_version()} on {platform.platform()}")
    print(f"Config: {config_path()}")
    print(f"Data:   {app_data_dir()}")
    print()
    failures: list[str] = []

    def report(name: str, ok: bool, detail: str) -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        if not ok:
            failures.append(name)

    cfg = load_config()
    report("Configuration", True,
           f"provider={cfg.asr_provider}, model={cfg.model}, hotkey={cfg.hotkey!r}, hands-free={cfg.hands_free_hotkey!r}")
    try:
        push = format_combo(parse_combo(cfg.hotkey))
        report("Hotkey syntax", bool(push), push or "empty")
    except Exception as exc:
        report("Hotkey syntax", False, str(exc))

    devices = list_input_devices()
    report("Audio devices", bool(devices), f"{len(devices)} input device(s)" if devices else "sounddevice found none")
    if devices and not args.skip_mic:
        capture = AudioCapture(device=cfg.input_device, max_seconds=10)
        try:
            capture.start()
            time.sleep(0.6)
            audio = capture.stop()
            peak = float(abs(audio).max()) if audio.size else 0.0
            ok = audio.size > 0
            report("Microphone capture", ok,
                   f"{audio.size} samples ({audio.size/16000:.2f}s), peak {peak:.3f}"
                   + ("" if peak > 0.001 else " (silent; check the selected microphone)"))
        except Exception as exc:
            report("Microphone capture", False, str(exc))
        finally:
            capture.close()
    else:
        report("Microphone capture", True, "skipped")

    report("Clipboard access", clipboard_accessible() if IS_WINDOWS else True,
           "ok" if IS_WINDOWS else "automatic paste not used on this OS")

    try:
        listener = KeyboardHotkeyListener(HotkeyStateMachine(cfg.hotkey, cfg.hands_free_hotkey), lambda _e: None)
        listener.start()
        try:
            time.sleep(0.15)
        finally:
            listener.stop()
        report("Global keyboard hook", True, "registered and removed")
    except Exception as exc:
        report("Global keyboard hook", False, str(exc))

    if cfg.asr_provider == "local" and not args.skip_model:
        print("\nLoading the local speech model (first run may download it)...")
        provider = LocalWhisperAsr(
            model=cfg.model, device=cfg.device, compute_type=cfg.compute_type,
            language=cfg.language, partial_preview=False,
        )
        t0 = time.perf_counter()
        try:
            provider.load()
            report("Speech model", True,
                   f"{cfg.model} on {provider.device}/{provider.compute_type} "
                   f"(loaded in {time.perf_counter() - t0:.2f}s)")
        except Exception as exc:
            report("Speech model", False, str(exc))
    elif cfg.asr_provider == "websocket":
        report("WebSocket ASR", bool(cfg.ws_url), cfg.ws_url or "ws_url is empty")
    else:
        report("Speech model", True, "skipped")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {', '.join(failures)}")
        return 1
    print("All checks passed.")
    return 0


def cmd_fake_server(args) -> int:
    setup_logging(console=False)
    from .fake_ws import FakeAsrServer

    server = FakeAsrServer(mode=args.mode, token=args.token, final_text=args.text, port=args.port)
    server.start()
    print(f"Fake WebSocket ASR is running at {server.url}")
    print(f"Token: {args.token}")
    print("Set Remote ASR -> asr_provider=websocket, ws_url and ws_token to these values.")
    print("Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.stop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="freeflow", description="FreeFlow dictation")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="show how to start the Electron desktop app")
    run.set_defaults(func=cmd_run)

    tr = sub.add_parser("transcribe", help="transcribe an audio file offline and print the text")
    tr.add_argument("file")
    tr.add_argument("--model", default=None, help="faster-whisper model size (tiny.en, base.en, small.en ...)")
    tr.add_argument("--language", default=None, help="language code; empty string auto-detects")
    tr.add_argument("--device", default=None, choices=["cpu", "cuda", "auto"])
    tr.add_argument("--raw", action="store_true", help="skip cleanup")
    tr.add_argument("--show-raw", action="store_true", help="show raw text on stderr")
    tr.add_argument("--json", action="store_true", help="print one JSON object")
    tr.add_argument("-v", "--verbose", action="store_true")
    tr.set_defaults(func=cmd_transcribe)

    diag = sub.add_parser("diagnose", help="check microphone, model, clipboard and hotkey hook")
    diag.add_argument("--skip-mic", action="store_true")
    diag.add_argument("--skip-model", action="store_true")
    diag.set_defaults(func=cmd_diagnose)

    fake = sub.add_parser("fake-server", help="run a local WebSocket ASR test server with canned text")
    fake.add_argument("--port", type=int, default=8765)
    fake.add_argument("--token", default="test-token")
    fake.add_argument("--text", default="This is a test of FreeFlow WebSocket mode.")
    fake.add_argument("--mode", default="normal", choices=["normal", "echo", "no_partials"])
    fake.set_defaults(func=cmd_fake_server)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not argv:
        return cmd_run([])
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 1
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
