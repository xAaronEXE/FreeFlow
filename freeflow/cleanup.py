"""Transcript cleanup: deterministic rules first, optional LLM second.

The rules are free and offline. The optional LLM step is off by default. It
uses any OpenAI-compatible chat completions endpoint and falls back to the rule
output on timeout, error, or when the model adds words that were not spoken.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from typing import Callable

from .commands import apply_spoken_commands
from .config import Config, app_rule_for
from .models import Context

log = logging.getLogger(__name__)

_FILLER_RE = re.compile(
    r"(?i)(?<![\w'])(?:u+h+m*|u+m+|u+h|e+r+m+|h+m+|m+h*m+)(?![\w'])[,.]?\s*"
)
_STUTTER_RE = re.compile(r"(?i)\b([a-z']{2,})\s+\1\b")
_STUTTER_ALLOW = {"had", "that"}  # real English, not a stutter
_ZERO_WIDTH = "\ufeff\u200b\u200c\u200d"
_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_PUNCT_RE = re.compile(r"\s+([,.;:!?])")
_CORRECTION_RE = re.compile(
    r"(?is)(^|[.!?]\s+|\n)([^.!?\n]*?),\s*(?:actually,?|no,?\s+i mean,?|i mean,|sorry,)\s+([^.!?\n]+[.!?]?)"
)


# -- deterministic steps ----------------------------------------------------

def remove_fillers(text: str) -> str:
    text = _FILLER_RE.sub("", text)
    # collapse stutters ("the the cat") but never touch "had had" style? keep simple
    def collapse(match: re.Match) -> str:
        word = match.group(1)
        return match.group(0) if word.lower() in _STUTTER_ALLOW else word

    previous = None
    while previous != text:
        previous = text
        text = _STUTTER_RE.sub(collapse, text)
    return text


def resolve_self_corrections(text: str) -> str:
    """'Let's meet at 6, actually let's do 7.' -> 'Let's do 7.'

    The corrected clause wins. The rule keeps the sentence opener if the
    correction starts with a verb phrase like "let's ...". This is deliberately
    conservative; the optional LLM does a better job with free-form repairs.
    """

    def repl(match: re.Match) -> str:
        lead = match.group(1)
        correction = match.group(3).strip()
        if correction:
            correction = correction[0].upper() + correction[1:]
        return lead + correction

    result = _CORRECTION_RE.sub(repl, text)
    # clean up doubled punctuation left behind
    result = re.sub(r"([,;:])\s*([.!?])", r"\2", result)
    return result


def apply_dictionary(text: str, dictionary: dict[str, str]) -> str:
    """Apply corrections (say -> write) and casing terms (term -> term).

    Keys and values are used as given. Longer keys run first so phrases win
    over shorter words. Matching is case-insensitive on whole words.
    """
    if not dictionary or not text:
        return text
    items = sorted(
        ((str(k).strip(), str(v)) for k, v in dictionary.items() if str(k).strip() and str(v) != ""),
        key=lambda kv: len(kv[0]),
        reverse=True,
    )
    for say, write in items:
        pattern = r"(?i)(?<![\w])" + re.escape(say) + r"(?![\w])"
        text = re.sub(pattern, lambda _m, w=write: w, text)
    return text


_VAR_RE = re.compile(r"\{([a-z_]+)\}", re.IGNORECASE)


def snippet_variables(now: float | None = None) -> dict[str, str]:
    """Values for {date}, {time}, {day}, {datetime} and {clipboard} in snippets."""
    moment = datetime.fromtimestamp(time.time() if now is None else now)
    return {
        "date": moment.strftime("%Y-%m-%d"),
        "time": moment.strftime("%H:%M"),
        "day": moment.strftime("%A"),
        "datetime": moment.strftime("%Y-%m-%d %H:%M"),
        "clipboard": "",
    }


def expand_snippet_variables(text: str, variables: dict[str, str] | None = None) -> str:
    """Replace {date}, {time}, {day}, {datetime} and {clipboard}. Unknown names stay."""
    values = snippet_variables()
    if variables:
        values.update({str(k).lower(): str(v) for k, v in variables.items()})
    return _VAR_RE.sub(lambda m: values.get(m.group(1).lower(), m.group(0)), str(text or ""))


def apply_snippets(text: str, snippets: dict[str, str], variables: dict[str, str] | None = None) -> str:
    """Replace spoken triggers with saved text.

    Standalone snippet: keep saved casing and punctuation.
    Snippet inside a sentence: lowercase the first letter and drop a final
    . ! ? when more words follow (same behavior as the Wispr Flow docs).
    Variables like {date}, {time}, {day}, {datetime} and {clipboard} are
    filled when the snippet is used.
    """
    if not snippets or not text:
        return text
    items = sorted(
        ((str(k).strip(), str(v)) for k, v in snippets.items() if str(k).strip()),
        key=lambda kv: len(kv[0]),
        reverse=True,
    )
    for trigger, expansion in items:
        pattern = re.compile(r"(?i)(?<![\w])" + re.escape(trigger) + r"(?![\w])")
        original = text

        def replace(match: re.Match) -> str:
            before = original[:match.start()]
            after = original[match.end():]
            value = expand_snippet_variables(expansion, variables)
            follows_text = bool(after.strip())
            preceded_text = bool(before.strip())
            if not value:
                if preceded_text and follows_text and not before.endswith(" ") and not after.startswith(" "):
                    return " "
                return ""
            if follows_text or preceded_text:
                if value[0].isupper() and value[:1].isalpha():
                    value = value[0].lower() + value[1:]
            if follows_text and value.rstrip()[-1:] in ".!?":
                value = value.rstrip()[:-1]
            joiner_before = ""
            if preceded_text and not before.endswith((" ", "\n", "\t")) and not value.startswith((" ", "\n")):
                joiner_before = " "
            joiner_after = ""
            if after and not after.startswith((" ", "\n", "\t", ".", ",", ";", ":", "!", "?")):
                joiner_after = " "
            return joiner_before + value + joiner_after

        # re.sub scans the original text only, so an expansion containing the
        # trigger can never be replaced again and every occurrence is handled.
        text = pattern.sub(replace, original)
    return text


def fix_capitalization(text: str) -> str:
    text = re.sub(r"\bi\b", "I", text)
    text = re.sub(r"\bi('(?:m|ll|ve|d|s))\b", r"I\1", text)

    def cap_first(s: str) -> str:
        for idx, ch in enumerate(s):
            if ch.isalpha():
                return s[:idx] + ch.upper() + s[idx + 1:]
        return s

    text = cap_first(text)
    # Capitalize after . ! ? and after a newline.
    text = re.sub(r"(?<=[.!?])(\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    text = re.sub(r"(?<=\n)([a-z])", lambda m: m.group(1).upper(), text)
    return text


def tidy_spacing(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for ch in _ZERO_WIDTH:
        text = text.replace(ch, "")
    text = _SPACE_RE.sub(" ", text)
    text = _MULTI_PUNCT_RE.sub(r"\1", text)
    # Remove spaces around newlines, and collapse 3+ newlines to 2.
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def apply_context_spacing(text: str, context: Context | None) -> str:
    """Add a leading/trailing space only when the caller gave cursor text."""
    if not text or context is None:
        return text
    before = context.before_text or ""
    after = context.after_text or ""
    if before and not before.endswith((" ", "\n", "\t")) and text[:1].isalnum():
        text = " " + text
    if after and not after.startswith((" ", "\n", "\t")) and text[-1:].isalnum() and after[:1].isalnum():
        text = text + " "
    return text


def rule_clean(raw: str, cfg: Config, context: Context | None = None,
               snippet_vars: dict[str, str] | None = None) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    app_rule = app_rule_for(cfg, context.app_name if context else "")
    dictionary = dict(cfg.dictionary or {})
    dictionary.update(app_rule.get("dictionary") or {})
    snippets = dict(cfg.snippets or {})
    snippets.update(app_rule.get("snippets") or {})
    text = tidy_spacing(text)
    if cfg.remove_fillers:
        text = tidy_spacing(remove_fillers(text))
    if cfg.resolve_corrections:
        text = tidy_spacing(resolve_self_corrections(text))
    if getattr(cfg, "spoken_commands", False):
        text = tidy_spacing(apply_spoken_commands(text))
        if not text:
            return ""
    text = tidy_spacing(apply_snippets(text, snippets, snippet_vars))
    text = tidy_spacing(apply_dictionary(text, dictionary))
    if cfg.capitalize:
        text = fix_capitalization(text)
    text = tidy_spacing(text)
    text = apply_context_spacing(text, context)
    # Final punctuation cleanup after snippets/corrections.
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"([,;:])([.!?])", r"\2", text)
    # Keep a trailing space that apply_context_spacing added on purpose.
    if context is not None and (context.after_text or "") and text.endswith(" "):
        return text
    return text.rstrip()


# -- optional LLM step ------------------------------------------------------

SYSTEM_PROMPT = """You clean up dictated text for insertion at the cursor.
Rules:
1. Output only the final text. No quotes, no preamble, no explanations.
2. Keep the speaker's words, tone and language. Do not add facts or names.
3. Remove filler words (um, uh, er, repeated words) and false starts.
4. Resolve spoken self-corrections: keep the last version the speaker gave.
5. Fix punctuation and capitalization. Make lists readable.
6. Keep names and terms exactly as in the dictionary context when they occur.
7. If nothing meaningful was said, output an empty string.
"""


def words_of(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[^\W_]+", text or "", flags=re.UNICODE)]


def llm_guard(raw: str, cleaned: str, allowed_terms: list[str] | None = None) -> str | None:
    """Return cleaned text only if it stays faithful to raw; else None.

    Cleanup may drop words (fillers, self-corrections) and change case or
    punctuation. It may not add words that the speaker never said. Dictionary
    terms are allowed because the raw transcript may have misheard them.
    """
    if cleaned is None:
        return None
    cleaned = cleaned.strip().strip('"').strip("“”").strip()
    if not cleaned:
        return ""
    if len(cleaned) > max(len(raw) * 1.3 + 20, len(raw) + 40):
        return None
    allowed_vocab: set[str] = set()
    for term in allowed_terms or []:
        allowed_vocab.update(words_of(str(term)))
    available = Counter(words_of(raw))
    for token in words_of(cleaned):
        if available[token] > 0:
            available[token] -= 1
            continue
        if token in allowed_vocab:
            # A dictionary term may replace one similar-sounding raw word, but
            # it cannot appear out of nowhere or more often than the audio did.
            best = None
            best_score = 0.0
            for candidate, count in available.items():
                if count <= 0 or len(candidate) < 3:
                    continue
                score = SequenceMatcher(None, candidate, token).ratio()
                if score > best_score:
                    best, best_score = candidate, score
            if best is not None and best_score >= 0.75:
                available[best] -= 1
                continue
        return None
    if len(words_of(cleaned)) > len(words_of(raw)):
        return None
    return cleaned


Transport = Callable[[dict, float], dict]


def http_chat_transport(config: Config) -> Transport:
    """OpenAI-compatible chat completions call with a hard socket timeout."""

    def transport(payload: dict, timeout_s: float) -> dict:
        base = (config.llm_base_url or "").rstrip("/")
        url = base if base.endswith("/chat/completions") else base + "/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if config.llm_api_key:
            headers["Authorization"] = f"Bearer {config.llm_api_key}"
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return json.loads(response.read().decode("utf-8"))

    return transport


class TextCleaner:
    def __init__(self, transport: Transport | None = None):
        self._transport = transport

    def clean(self, raw: str, cfg: Config, context: Context | None = None,
              snippet_variables: dict[str, str] | None = None) -> str:
        raw = (raw or "").strip()
        if not raw or not cfg.cleanup_enabled:
            return raw
        rule = rule_clean(raw, cfg, context, snippet_variables)
        if not cfg.llm_enabled or not rule:
            return rule

        transport = self._transport or http_chat_transport(cfg)
        prompt_terms = ""
        if context and context.dictionary_context:
            prompt_terms = "Dictionary: " + ", ".join(context.dictionary_context[:100])
        user = raw
        if prompt_terms:
            user = prompt_terms + "\n\nTranscript:\n" + raw
        payload = {
            "model": cfg.llm_model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ],
        }
        started = time.perf_counter()
        try:
            response = transport(payload, cfg.llm_timeout_ms / 1000.0)
            content = response["choices"][0]["message"]["content"]
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, TypeError, ValueError) as exc:
            log.warning("LLM cleanup failed after %.0f ms, using rule text: %s",
                        (time.perf_counter() - started) * 1000.0, exc)
            return rule
        if (time.perf_counter() - started) * 1000.0 > cfg.llm_timeout_ms * 1.5:
            return rule
        allowed: list[str] = []
        if context and context.dictionary_context:
            allowed.extend(context.dictionary_context)
        allowed.extend(str(v) for v in cfg.dictionary.values())
        checked = llm_guard(rule, content if isinstance(content, str) else None, allowed)
        if checked is None:
            log.warning("LLM cleanup added unspoken words; using rule text")
            return rule
        if not checked:
            return rule
        if cfg.capitalize:
            checked = fix_capitalization(checked)
        return checked.strip()
