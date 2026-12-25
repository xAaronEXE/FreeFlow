"""Spoken edit and format commands.

These are small, deterministic phrases you can say while dictating. They run
on the cleaned transcript, before snippets and dictionary terms, and only when
``cfg.spoken_commands`` is on.

Commands (case-insensitive, whole words):
  scratch that / delete that   remove the sentence you just spoke
  new line                     line break
  new paragraph                blank line
  period / full stop           .
  comma                        ,
  question mark                ?
  exclamation mark / point     !
  colon                        :
  semicolon                    ;
"""

from __future__ import annotations

import re

_SCRATCH_RE = re.compile(r"(?i)(?<![\w'])(?:scratch|delete)\s+that(?![\w'])")
_PUNCT_RE = re.compile(
    r"(?i)(?<![\w'])("
    r"exclamation\s+(?:mark|point)"
    r"|question\s+mark"
    r"|semi[\s-]?colon"
    r"|full\s+stop"
    r"|colon"
    r"|comma"
    r"|period"
    r")(?![\w'])"
)
_PUNCT_MAP = {
    "exclamation mark": "!",
    "exclamation point": "!",
    "question mark": "?",
    "semicolon": ";",
    "semi-colon": ";",
    "semi colon": ";",
    "full stop": ".",
    "colon": ":",
    "comma": ",",
    "period": ".",
}
_NEWLINE_RE = re.compile(r"(?i)(?<![\w'])(new\s+paragraph|new\s+line)(?![\w'])")


def _remove_last_sentence(before: str) -> str:
    """Drop the last sentence or clause from text before a scratch command."""
    text = before.rstrip()
    if not text:
        return ""
    # Match from the start, or after sentence punctuation / a newline, to the end.
    cleaned = re.sub(r"(?s)(^|[.!?]\s+|\n+)[^.!?\n]*[.!?]?\s*$", r"\1", text).strip()
    return cleaned


def _apply_scratch(text: str) -> str:
    guard = 0
    while guard < 20:
        guard += 1
        match = _SCRATCH_RE.search(text)
        if not match:
            break
        before = text[:match.start()].rstrip()
        after = text[match.end():].lstrip()
        kept = _remove_last_sentence(before)
        if kept and after:
            text = kept + " " + after
        else:
            text = kept or after
    return text


def apply_spoken_commands(text: str) -> str:
    """Apply spoken edit and format commands to a cleaned transcript."""
    value = str(text or "")
    if not value:
        return value
    value = _NEWLINE_RE.sub(
        lambda m: "\n\n" if m.group(1).lower().replace("  ", " ").endswith("paragraph") else "\n",
        value,
    )
    value = re.sub(r"[ \t]*\n[ \t]*", "\n", value)
    value = _apply_scratch(value)

    def punct(match: re.Match) -> str:
        phrase = re.sub(r"\s+", " ", match.group(1).lower().strip())
        return _PUNCT_MAP.get(phrase, match.group(0))

    value = _PUNCT_RE.sub(punct, value)
    # A punctuation command must sit on the word before it, not on its own line.
    value = re.sub(r"[ \t]+([,.;:!?])", r"\1", value)
    value = re.sub(r"\n+([,.;:!?])", r"\1", value)
    return value.strip()
