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

from .speedtest import TYPING_WPM_MAX, TYPING_WPM_MIN, normalize_speed_test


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


def app_key(app_name: str) -> str:
    """Normalize an app name to the key used in per-app rules (exe stem, lowercase)."""
    name = str(app_name or "").strip().lower().replace("/", "\\").rsplit("\\", 1)[-1]
    return name[:-4] if name.endswith(".exe") else name


def normalize_app_rules(rules: Any) -> dict[str, dict[str, Any]]:
    """Keep only valid per-app overrides: dictionary, snippets and insert method."""
    result: dict[str, dict[str, Any]] = {}
    if not isinstance(rules, dict):
        return result
    for raw_name, raw_rule in rules.items():
        name = app_key(raw_name)
        if not name or not isinstance(raw_rule, dict):
            continue
        clean: dict[str, Any] = {}
        dictionary = raw_rule.get("dictionary")
        if isinstance(dictionary, dict):
            entries = {str(k).strip()[:60]: str(v).strip()[:60]
                       for k, v in dictionary.items() if str(k).strip() and str(v).strip()}
            if entries:
                clean["dictionary"] = entries
        snippets = raw_rule.get("snippets")
        if isinstance(snippets, dict):
            entries = {str(k).strip()[:60]: str(v).strip()[:2000]
                       for k, v in snippets.items() if str(k).strip() and str(v).strip()}
            if entries:
                clean["snippets"] = entries
        method = str(raw_rule.get("insert_method") or "").strip().lower()
        if method in ("clipboard", "type"):
            clean["insert_method"] = method
        if clean:
            result[name] = clean
    return result


def app_rule_for(cfg: "Config", app_name: str) -> dict[str, Any]:
    """Return the per-app rule for an app name, or an empty dict."""
    rule = (getattr(cfg, "app_rules", None) or {}).get(app_key(app_name))
    return rule if isinstance(rule, dict) else {}


# Choices for the onboarding user profile. They stay on this PC.
PROFILE_USE_CASES = ("messages", "documents", "code", "mixed")
PROFILE_TYPING_LEVELS = ("unsure", "slow", "average", "fast")


def normalize_profile(value: Any) -> dict[str, Any]:
    """Return a complete, safe user profile: name, main use, typing guess."""
    data = value if isinstance(value, dict) else {}
    name = " ".join(str(data.get("name") or "").split())[:40]
    use_case = str(data.get("use_case") or "mixed").strip().lower()
    if use_case not in PROFILE_USE_CASES:
        use_case = "mixed"
    level = str(data.get("typing_level") or "unsure").strip().lower()
    if level not in PROFILE_TYPING_LEVELS:
        level = "unsure"
    try:
        updated_at = max(0, int(data.get("updated_at") or 0))
    except (TypeError, ValueError):
        updated_at = 0
    return {"name": name, "use_case": use_case, "typing_level": level, "updated_at": updated_at}


@dataclass
class Config:
    # Hotkeys
    hotkey: str = "ctrl+alt"                # push-to-talk, hold to record
    hands_free_hotkey: str = "ctrl+alt+space"
    pause_hotkey: str = "ctrl+shift+p"      # pause or resume hands-free recording
    cancel_key: str = "esc"
    short_tap_ms: int = 500                 # shorter push-to-talk tap is ignored
    cancel_window_ms: int = 1000            # another key early in push-to-talk cancels
    max_record_seconds: int = 120

    # Hands-free behaviour
    hands_free_auto_stop_ms: int = 0        # 0 = off; stop after this much silence
    hands_free_continuous: bool = False     # listen again after each insert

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
    spoken_commands: bool = True            # "period", "new line", "scratch that"
    capitalize: bool = True
    llm_enabled: bool = False
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_ms: int = 1500

    # Personalization
    dictionary: dict[str, str] = field(default_factory=dict)
    snippets: dict[str, str] = field(default_factory=dict)
    app_rules: dict[str, dict[str, Any]] = field(default_factory=dict)

    # Text insertion
    insert_method: str = "auto"             # auto | clipboard | type
    restore_clipboard: bool = True
    paste_delay_ms: int = 60
    restore_delay_ms: int = 250

    # Data / UI
    history_enabled: bool = True
    history_limit: int = 500
    show_overlay: bool = True
    display_id: str = ""                    # "" = primary display
    bar_position: str = "right"             # right | top-right | bottom-right
    caption_size: str = "medium"            # small | medium | large
    onboarding_done: bool = False
    update_channel: str = "stable"           # stable | prerelease

    # User profile and fair speed test (all local)
    profile: dict[str, Any] = field(default_factory=lambda: normalize_profile(None))
    speed_test: dict[str, Any] = field(default_factory=dict)  # last fair speed test record
    typing_wpm: int = 0                     # measured typing speed; 0 = default 40 wpm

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
        # Existing installs from before the welcome guide exist: do not show it.
        if data and "onboarding_done" not in data:
            cfg.onboarding_done = True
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
                elif key == "app_rules":
                    if isinstance(value, dict):
                        setattr(cfg, key, value)
                elif key in ("profile", "speed_test"):
                    if isinstance(value, dict):
                        setattr(cfg, key, value)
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
        if self.bar_position not in ("right", "top-right", "bottom-right"):
            self.bar_position = "right"
        if self.caption_size not in ("small", "medium", "large"):
            self.caption_size = "medium"
        if self.update_channel not in ("stable", "prerelease"):
            self.update_channel = "stable"
        self.pause_hotkey = str(self.pause_hotkey or "").strip()
        self.display_id = str(self.display_id or "").strip()
        self.app_rules = normalize_app_rules(self.app_rules)
        self.profile = normalize_profile(self.profile)
        self.speed_test = normalize_speed_test(self.speed_test)
        try:
            self.typing_wpm = int(self.typing_wpm or 0)
        except (TypeError, ValueError):
            self.typing_wpm = 0
        if not (TYPING_WPM_MIN <= self.typing_wpm <= TYPING_WPM_MAX):
            self.typing_wpm = 0
        auto_stop = int(self.hands_free_auto_stop_ms or 0)
        self.hands_free_auto_stop_ms = 0 if auto_stop < 800 else min(15000, auto_stop)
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
