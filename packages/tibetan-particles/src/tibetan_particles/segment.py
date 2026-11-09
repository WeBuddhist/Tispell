"""Optional Botok helper: word tokens with exact character offsets.

Botok is not required. Without it, tokenize() returns None and callers fall back
to plain string rules. Install Python botok with `pip install -e .[botok]`, or the
Rust port with `pip install -e .[botok-rs]` (needs a Rust toolchain; no PyPI wheel).

Backend choice (first match wins unless overridden):
  1. env TIBETAN_PARTICLES_TOKENIZER (or the older TISPELL_TOKENIZER) = rs | py | none
  2. else botok_rs if importable
  3. else Python botok if importable
  4. else None (regex fallback)

botok-rs returns byte offsets; this module converts them to character offsets so
Tok.start / Tok.end stay usable as Python string indices.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from botok import WordTokenizer as PyWordTokenizer
except ImportError:
    PyWordTokenizer = None

try:
    from botok_rs import WordTokenizer as RsWordTokenizer
except ImportError:
    RsWordTokenizer = None

# True if any Botok backend is importable (env may still force none).
HAS_BOTOK = PyWordTokenizer is not None or RsWordTokenizer is not None
HAS_BOTOK_RS = RsWordTokenizer is not None
HAS_BOTOK_PY = PyWordTokenizer is not None

_TOKENIZER = None
_BACKEND = None  # "rs" | "py" | None after last get_tokenizer()


@dataclass(frozen=True)
class Tok:
    text: str      # exactly text[start:end], including a trailing tsheg
    start: int
    end: int
    pos: str       # Botok part of speech, "PART" for particles, "" for punctuation
    chunk: str     # Botok chunk type: "TEXT", "PUNCT", ...
    n_syl: int     # number of syllables in the token


def _byte_to_char_table(text: str):
    """Map UTF-8 byte offset -> character index for `text`.

    table[b] is the character index of the character that starts at byte b.
    Length is len(utf8)+1 so an end offset equal to the byte length is valid.
    """
    encoded = text.encode("utf-8")
    table = [0] * (len(encoded) + 1)
    char_i = 0
    byte_i = 0
    for ch in text:
        n = len(ch.encode("utf-8"))
        for _ in range(n):
            table[byte_i] = char_i
            byte_i += 1
        char_i += 1
    table[len(encoded)] = char_i
    return table


def _resolve_backend():
    """Return 'rs', 'py', or None from env + availability."""
    raw = (os.environ.get("TIBETAN_PARTICLES_TOKENIZER")
           or os.environ.get("TISPELL_TOKENIZER", "")).strip().lower()
    if raw in ("none", "off", "0", "false"):
        return None
    if raw in ("rs", "botok_rs", "botok-rs", "rust"):
        return "rs" if RsWordTokenizer is not None else None
    if raw in ("py", "python", "botok"):
        return "py" if PyWordTokenizer is not None else None
    if raw:
        # Unknown value: treat as forced off rather than guessing.
        return None
    if RsWordTokenizer is not None:
        return "rs"
    if PyWordTokenizer is not None:
        return "py"
    return None


def active_backend():
    """The backend tokenize() will use: 'rs', 'py', or None."""
    return _resolve_backend()


def get_tokenizer():
    """The shared WordTokenizer for the active backend, built on first use."""
    global _TOKENIZER, _BACKEND
    backend = _resolve_backend()
    if backend is None:
        _BACKEND = None
        return None
    # Rebuild if env switched backends since last call.
    if _TOKENIZER is not None and _BACKEND != backend:
        _TOKENIZER = None
    if _TOKENIZER is None:
        if backend == "rs":
            _TOKENIZER = RsWordTokenizer()
        else:
            _TOKENIZER = PyWordTokenizer()
        _BACKEND = backend
    return _TOKENIZER


def _tokens_from_py(tk, text):
    out = []
    for t in tk.tokenize(text, split_affixes=False):
        end = t.start + t.len
        if text[t.start:end] != t.text:
            return None
        out.append(Tok(t.text, t.start, end, t.pos or "", t.chunk_type,
                       len(t.syls) if t.syls else 0))
    return out


def _tokens_from_rs(tk, text):
    # botok-rs: start/len are UTF-8 byte offsets. Convert to character indices.
    table = _byte_to_char_table(text)
    out = []
    raw = tk.tokenize(text, split_affixes=False)
    for t in raw:
        end_byte = t.start + t.len
        if t.start < 0 or end_byte > len(table) - 1:
            return None
        start = table[t.start]
        end = table[end_byte]
        if text[start:end] != t.text:
            return None
        syls = t.syls if getattr(t, "syls", None) else None
        n_syl = len(syls) if syls else 0
        pos = t.pos or ""
        chunk = t.chunk_type or ""
        out.append(Tok(t.text, start, end, pos, chunk, n_syl))
    return out


def tokenize(text):
    """Botok tokens of `text`, or None if Botok is missing or its offsets do not
    line up with the text (callers then use their string-rule fallback)."""
    backend = _resolve_backend()
    if backend is None:
        return None
    tk = get_tokenizer()
    if tk is None:
        return None
    if backend == "rs":
        return _tokens_from_rs(tk, text)
    return _tokens_from_py(tk, text)


def reset_tokenizer_cache():
    """Drop the cached tokenizer (for tests that switch TISPELL_TOKENIZER)."""
    global _TOKENIZER, _BACKEND
    _TOKENIZER = None
    _BACKEND = None
