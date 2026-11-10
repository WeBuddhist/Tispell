"""Spans of text the particle fixer must leave alone.

Two kinds, both deliberately conservative (when unsure, a span is not protected):

  mantra  a clause between shads that is Sanskrit transliteration: it has at least two
          syllables with a mark only Sanskrit uses (see SANSKRIT_MARKS), or it opens with
          ཨོཾ. The whole clause is protected.
  quote   text between a matching pair of quotation marks: “…”, ‘…’, «…», 「…」, 『…』, "…", ༺…༻.

Quotation in running Tibetan is mostly marked with ཞེས / ཅེས after the quoted words, with no
bracket at all. That form is not detected here, so it is not protected.

This module only reports spans. The neural model still corrects these blocks; only the
particle rule is kept out of them.
"""
import re
from collections import namedtuple

Span = namedtuple("Span", "start end kind")

# Marks used in Sanskrit transliteration but not in ordinary Tibetan words: ཱ ཱི ཱུ and the
# vocalic vowels, the candrabindu family ྀ ཱྀ ྂ ྃ ྄, and the letters ཎ ཛྷ ཀྵ with ྵ ྐྵ ྫྷ.
SANSKRIT_MARKS = frozenset(
    "ཱཱཱིུྲྀཷླྀཹ"   # long and vocalic vowel signs
    "྄ཱྀྀྂྃ"                # reversed i, ཱྀ, ྂ, ྃ, halanta
    "ཎཛཀྵ"                             # ཎ ཛྷ ཀྵ
    "ྫྵྐྵ"                             # ྫྷ ྵ ྐྵ
)
OPENS_WITH_OM = re.compile(r"\s*ཨོ[ཾྃ]")
CLAUSE = re.compile(r"[^།]+")
QUOTES = re.compile("|".join([
    "“[^”]*”", "‘[^’]*’", "«[^»]*»", "「[^」]*」", "『[^』]*』", '"[^"]*"', "༺[^༻]*༻",
]))


def _marked_syllables(clause):
    return sum(1 for syl in clause.split("་") if any(c in SANSKRIT_MARKS for c in syl))


def _merge(spans):
    out = []
    for s in sorted(spans, key=lambda s: (s.start, s.end)):
        if out and s.start <= out[-1].end:
            last = out[-1]
            kind = last.kind if last.kind == s.kind else "mantra+quote"
            out[-1] = Span(last.start, max(last.end, s.end), kind)
        else:
            out.append(s)
    return out


def protected_spans(text):
    """Spans (start, end, kind) of mantra clauses and bracket quotes in `text`, sorted, merged."""
    spans = []
    for m in CLAUSE.finditer(text):
        clause = m.group()
        if OPENS_WITH_OM.match(clause) or _marked_syllables(clause) >= 2:
            spans.append(Span(m.start(), m.end(), "mantra"))
    spans += [Span(m.start(), m.end(), "quote") for m in QUOTES.finditer(text)]
    return _merge(spans)
