"""Configuration load, save and defaults.

The config is a plain JSON file. Unknown keys are ignored so old configs keep
working after an upgrade.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def app_data_dir() -> Path:
    """Return the folder for config, logs and history."""
    override = os.environ.get("FREEFLOW_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "FreeFlow"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FreeFlow"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "FreeFlow"


def config_path() -> Path:
    return app_data_dir() / "config.json"


@dataclass
class Config:
    # Hotkeys
    hotkey: str = "ctrl+alt"                # push-to-talk, hold to record
    hands_free_hotkey: str = "ctrl+alt+space"
    cancel_key: str = "esc"
    short_tap_ms: int = 500                 # shorter push-to-talk tap is ignored
    cancel_window_ms: int = 1000            # another key early in push-to-talk cancels
    max_record_seconds: int = 120

    # Audio
    input_device: int | str | None = None   # None = system default
    sample_rate: int = 16000

    # Speech recognition
    asr_provider: str = "local"             # local | websocket
    model: str = "base.en"                  # faster-whisper model size or local path
    device: str = "cpu"                     # cpu | cuda | auto
    compute_type: str = "int8"              # int8 | float16 | auto ...
    language: str = "en"                    # "" = auto detect
    beam_size: int = 1
    vad_filter: bool = True
    partial_preview: bool = True
    use_dictionary_prompt: bool = True
    ws_url: str = ""
    ws_token: str = ""
    ws_commit_timeout_ms: int = 2000
    ws_connect_timeout_ms: int = 1500
    ws_auth_timeout_ms: int = 1000

    # Cleanup
    cleanup_enabled: bool = True
    remove_fillers: bool = True
    resolve_corrections: bool = True
    capitalize: bool = True
    llm_enabled: bool = False
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_ms: int = 1500

    # Personalization
    dictionary: dict[str, str] = field(default_factory=dict)
    snippets: dict[str, str] = field(default_factory=dict)

    # Text insertion
    insert_method: str = "auto"             # auto | clipboard | type
    restore_clipboard: bool = True
    paste_delay_ms: int = 60
    restore_delay_ms: int = 250

    # Data / UI
    history_enabled: bool = True
    history_limit: int = 500
    show_overlay: bool = True

    version: int = 1

    def copy(self) -> "Config":
        return copy.deepcopy(self)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Config":
        cfg = cls()
        if not isinstance(data, dict):
            return cfg
        valid = {f.name: f for f in dataclasses.fields(cls)}
        for key, value in data.items():
            f = valid.get(key)
            if f is None:
                continue
            current = getattr(cfg, key)
            try:
                if key in ("dictionary", "snippets"):
                    if isinstance(value, dict):
                        setattr(cfg, key, {str(k): str(v) for k, v in value.items()})
                elif isinstance(current, bool):
                    setattr(cfg, key, bool(value))
                elif isinstance(current, int) and not isinstance(current, bool):
                    setattr(cfg, key, int(value))
                elif key == "input_device":
                    if value is None or isinstance(value, (int, str)):
                        setattr(cfg, key, value)
                elif isinstance(current, str):
                    setattr(cfg, key, str(value))
                elif current is None:
                    setattr(cfg, key, value)
            except (TypeError, ValueError):
                continue
        cfg.normalize()
        return cfg

    def normalize(self) -> None:
        """Clamp values to safe ranges and fix enum-like fields."""
        if self.asr_provider not in ("local", "websocket"):
            self.asr_provider = "local"
        if self.device not in ("cpu", "cuda", "auto"):
            self.device = "cpu"
        if self.insert_method not in ("auto", "clipboard", "type"):
            self.insert_method = "auto"
        self.short_tap_ms = max(150, min(2000, self.short_tap_ms))
        self.cancel_window_ms = max(0, min(5000, self.cancel_window_ms))
        self.max_record_seconds = max(5, min(300, self.max_record_seconds))
        self.beam_size = max(1, min(5, self.beam_size))
        self.ws_commit_timeout_ms = max(200, min(30000, self.ws_commit_timeout_ms))
        self.ws_connect_timeout_ms = max(200, min(10000, self.ws_connect_timeout_ms))
        self.ws_auth_timeout_ms = max(200, min(10000, self.ws_auth_timeout_ms))
        self.llm_timeout_ms = max(200, min(10000, self.llm_timeout_ms))
        self.paste_delay_ms = max(0, min(2000, self.paste_delay_ms))
        self.restore_delay_ms = max(0, min(3000, self.restore_delay_ms))
        self.history_limit = max(0, min(5000, self.history_limit))

    @property
    def data_dir(self) -> Path:
        return app_data_dir()

    def save(self, path: Path | None = None) -> Path:
        target = Path(path) if path else config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
        return target


def load_config(path: Path | None = None) -> Config:
    target = Path(path) if path else config_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return Config()
    cfg = Config.from_dict(data)
    cfg.normalize()
    return cfg


# -- text formats used by the settings window ---------------------------------

def dictionary_to_lines(dictionary: dict[str, str]) -> str:
    lines = []
    for key, value in dictionary.items():
        if key == value:
            lines.append(key)
        else:
            lines.append(f"{key} => {value}")
    return "\n".join(lines)


def lines_to_dictionary(text: str) -> dict[str, str]:
    """Parse 'term' or 'said => write' lines into a dictionary map."""
    result: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=>" in line:
            left, right = line.split("=>", 1)
            key, value = left.strip(), right.strip()
        else:
            key = value = line
        if not key or not value:
            continue
        result[key[:60]] = value[:60]
    return result


def snippets_to_lines(snippets: dict[str, str]) -> str:
    return "\n".join(f"{key} => {value.replace(chr(10), r'\n')}" for key, value in snippets.items())


def lines_to_snippets(text: str) -> dict[str, str]:
    """Parse 'trigger => expansion' lines. A literal \\n becomes a newline."""
    result: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=>" not in line:
            continue
        trigger, expansion = line.split("=>", 1)
        trigger = trigger.strip()
        expansion = expansion.strip().replace("\\n", "\n")
        if trigger and expansion:
            result[trigger[:60]] = expansion[:2000]
    return result
