"""Optional Botok helper: word tokens with exact character offsets.

Botok is not required. Without it, tokenize() returns None and callers fall back
to plain string rules. Install it with `pip install -e .[botok]`.
"""
from dataclasses import dataclass

try:
    from botok import WordTokenizer
except ImportError:
    WordTokenizer = None

HAS_BOTOK = WordTokenizer is not None
_TOKENIZER = None


@dataclass(frozen=True)
class Tok:
    text: str      # exactly text[start:end], including a trailing tsheg
    start: int
    end: int
    pos: str       # Botok part of speech, "PART" for particles, "" for punctuation
    chunk: str     # Botok chunk type: "TEXT", "PUNCT", ...
    n_syl: int     # number of syllables in the token


def get_tokenizer():
    """The shared Botok WordTokenizer, built on first use (about a second)."""
    global _TOKENIZER
    if not HAS_BOTOK:
        return None
    if _TOKENIZER is None:
        _TOKENIZER = WordTokenizer()
    return _TOKENIZER


def tokenize(text):
    """Botok tokens of `text`, or None if Botok is missing or its offsets do not
    line up with the text (callers then use their string-rule fallback)."""
    tk = get_tokenizer()
    if tk is None:
        return None
    out = []
    for t in tk.tokenize(text, split_affixes=False):
        end = t.start + t.len
        if text[t.start:end] != t.text:
            return None
        out.append(Tok(t.text, t.start, end, t.pos or "", t.chunk_type,
                       len(t.syls) if t.syls else 0))
    return out
