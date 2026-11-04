"""Genitive / agentive particle post-processing. Replacement only.

A wrong form of ཀྱི / གྱི / གི (and ཀྱིས / གྱིས / གིས) is swapped for the form the final
letter of the syllable before it calls for:

    ག ང           -> གི
    ད བ ས         -> ཀྱི
    ན མ ར ལ       -> གྱི

Rules, in order of importance:
  * Replacement only: an existing particle is swapped, a particle is never inserted
    or deleted, and nothing else in the text changes.
  * Ambiguous particles (ལ, དུ, ཏུ, ར, མ་, single letters) are left to the model.
  * A syllable of one letter ("ང་", "ག་", "མ་") has no suffix, so it never decides
    the form.
  * Anything overlapping SAFE_WHITELIST is left alone.

With Botok installed, a particle is only touched when Botok tags it as a standalone
particle (pos PART) that directly follows a word token in the same chunk, so a
syllable that belongs to a longer word (a name, དུ་མ་, ཤིན་ཏུ་) is never mistaken for
the particle. Without Botok, the same rule runs as a regex.
"""
import re
from collections import namedtuple

from .segment import HAS_BOTOK, tokenize

TSHEG = "་"

SAFE_WHITELIST = {"ཤིན་ཏུ", "ཀུན་ཏུ", "རྟག་ཏུ", "ཡོངས་སུ", "རབ་ཏུ", "མངོན་སུམ"}

GENITIVE_FORM = {}
for _letters, _form in (("གང", "གི"), ("སདབ", "ཀྱི"), ("ནམརལ", "གྱི")):
    for _l in _letters:
        GENITIVE_FORM[_l] = _form

GENITIVE = {"ཀྱི", "གྱི", "གི"}
AGENTIVE = {"ཀྱིས", "གྱིས", "གིས"}

# Fallback when Botok is missing. At least two characters before the particle's tsheg,
# so a one-letter syllable never counts as having a suffix.
GENITIVE_RE = re.compile(r"([^་།\s]+([གངསདབནམརལ]))་(ཀྱི|གྱི|གི)(ས?)(?=[་།\s]|$)")

Edit = namedtuple("Edit", "start end found expected")


def _protected_spans(text):
    return [m.span() for w in SAFE_WHITELIST for m in re.finditer(re.escape(w), text)]


def _overlaps(start, end, spans):
    return any(start < e and s < end for s, e in spans)


def _regex_edits(text):
    protected = _protected_spans(text)
    out = []
    for m in GENITIVE_RE.finditer(text):
        if _overlaps(m.start(), m.end(), protected):
            continue
        found, expected = m.group(3) + m.group(4), GENITIVE_FORM[m.group(2)] + m.group(4)
        if found != expected:
            out.append(Edit(m.start(3), m.end(4), found, expected))
    return out


def _botok_edits(text, toks):
    protected = _protected_spans(text)
    out = []
    for i in range(1, len(toks)):
        tok, prev = toks[i], toks[i - 1]
        base = tok.text.rstrip(TSHEG)
        if tok.chunk != "TEXT" or tok.pos != "PART" or base not in GENITIVE | AGENTIVE:
            continue
        # directly after a word token: no shad or space in between, previous is not itself a particle
        if prev.chunk != "TEXT" or prev.pos == "PART" or prev.end != tok.start or not prev.text.endswith(TSHEG):
            continue
        last = prev.text.rstrip(TSHEG).split(TSHEG)[-1]
        if len(last) < 2 or last[-1] not in GENITIVE_FORM:
            continue
        if _overlaps(prev.start, tok.end, protected):
            continue
        expected = GENITIVE_FORM[last[-1]] + ("ས" if base in AGENTIVE else "")
        if expected != base:
            out.append(Edit(tok.start, tok.start + len(base), base, expected))
    return out


def genitive_edits(text, use_botok=None):
    """The swaps fix_genitive_particles would make, as Edit(start, end, found, expected).
    use_botok: None = Botok when available, True = require it, False = regex only."""
    if use_botok is not False:
        toks = tokenize(text)
        if toks is not None:
            return _botok_edits(text, toks)
        if use_botok:
            raise RuntimeError("Botok is not installed or could not segment this text; "
                               "pip install -e .[botok]")
    return _regex_edits(text)


def fix_genitive_particles(text, use_botok=None):
    """Replace wrong genitive/agentive forms; see the module docstring."""
    for e in sorted(genitive_edits(text, use_botok), key=lambda e: -e.start):
        text = text[:e.start] + e.expected + text[e.end:]
    return text
