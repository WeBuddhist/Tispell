"""Guards: decide, edit by edit, which of the model's changes to keep.

The model's output is compared with its input syllable by syllable. Each change (an "edit") is
accepted or rejected on its own; rejected edits are put back to the original text. Nothing here
runs the model or needs torch.

Rules (each is off unless set):
  min_score           reject edits in a piece the model was not confident about
  skip_edge_only      reject edits that only add or remove a trailing tsheg, shad or space
  protect             reject edits that touch a mantra or a quotation
  reject_valid_swap   reject an edit that replaces dictionary-valid syllables with other
                      dictionary-valid syllables (a word swapped for another word)
  require_valid_new   reject an edit whose new syllables are not all dictionary-valid
  max_change_ratio    reject every edit of a line when more than this share of its syllables
                      changed (a rewrite)

The two dictionary rules need the `hunspell` program and the hunspell-bo dictionary.
"""
import re
import shutil
import subprocess
from dataclasses import dataclass, fields
from difflib import SequenceMatcher
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

TOKEN = re.compile(r"[^་།]*་|[^་།]*།+|[^་།]+")   # a shad ends a token too, so changes either side of it stay apart
PIECE = re.compile(r"[^།]*།+|[^།]+")
EDGE = "་། \t\n༎༑"


@dataclass(frozen=True)
class GuardSettings:
    min_score: Optional[float] = None
    skip_edge_only: bool = False
    protect: bool = False
    reject_valid_swap: bool = False
    require_valid_new: bool = False
    max_change_ratio: Optional[float] = None

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @property
    def needs_dictionary(self) -> bool:
        return self.reject_valid_swap or self.require_valid_new


# Measured settings (see README, "Guards"). The cut-offs are score quantiles of this model's
# beam scores on the validation rows, so they only mean something for BDRC/tibetan-byt5-v12b.
PRESETS = {
    "off": None,
    "balanced": GuardSettings(min_score=-0.0167, skip_edge_only=True, protect=True),
    "strict": GuardSettings(min_score=-0.0095, skip_edge_only=True, protect=True),
}


@dataclass
class Edit:
    start: int            # offset into the original line
    end: int
    original: str
    corrected: str
    piece: int            # index of the first model piece the edit touches (-1 if none)
    last_piece: int = -1  # index of the last piece it touches (an edit can straddle two)
    accepted: bool = True
    reason: str = ""


def tokens(text: str) -> List[str]:
    return TOKEN.findall(text)


def clean(token: str) -> str:
    return token.strip(EDGE)


def make_invalid_fn(dictionary: str) -> Callable[[Sequence[str]], Set[str]]:
    """Return f(syllables) -> the ones hunspell-bo rejects. Results are cached."""
    if not shutil.which("hunspell"):
        raise RuntimeError("the dictionary rules need the `hunspell` program (brew install hunspell)")
    cache: Dict[str, bool] = {}

    def invalid(sylls: Sequence[str]) -> Set[str]:
        todo = sorted({s for s in sylls if s and s not in cache})
        for i in range(0, len(todo), 5000):
            part = todo[i:i + 5000]
            out = subprocess.run(["hunspell", "-d", dictionary, "-l"], input="\n".join(part) + "\n",
                                 capture_output=True, text=True).stdout.split()
            bad = set(out) & set(part)
            for s in part:
                cache[s] = s in bad
        return {s for s in sylls if cache.get(s)}

    return invalid


def piece_spans(text: str, scores: Sequence[float]) -> List[Tuple[int, int, Optional[float]]]:
    """Character span and model score of each piece. Blank pieces have no score."""
    out, pos, k = [], 0, 0
    for p in PIECE.findall(text):
        sc = None
        if p.strip():
            sc = scores[k] if k < len(scores) else None
            k += 1
        out.append((pos, pos + len(p), sc))
        pos += len(p)
    return out


def find_edits(original: str, corrected: str, scores: Sequence[float] = (),
               pieces: Optional[Sequence[Tuple[int, int, Optional[float]]]] = None) -> List[Edit]:
    """`pieces` lists (start, end, score) of the parts the model saw; by default they are
    worked out from shads, which is only right when no part was cut at a tsheg."""
    a, b = tokens(original), tokens(corrected)
    offs = [0]
    for t in a:
        offs.append(offs[-1] + len(t))
    spans = list(pieces) if pieces is not None else piece_spans(original, scores)
    edits = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        start = offs[i1]
        end = offs[i2]
        piece = next((k for k, (s, e, _) in enumerate(spans) if s <= start < e), len(spans) - 1)
        last = next((k for k, (s, e, _) in enumerate(spans) if s < end <= e), piece)
        edits.append(Edit(start, end, "".join(a[i1:i2]), "".join(b[j1:j2]), piece, max(piece, last)))
    return edits


def apply_guards(original: str, corrected: str, scores: Sequence[float] = (),
                 settings: GuardSettings = GuardSettings(),
                 invalid: Optional[Callable[[Sequence[str]], Set[str]]] = None,
                 protected: Sequence[Tuple[int, int]] = (),
                 pieces: Optional[Sequence[Tuple[int, int, Optional[float]]]] = None):
    """Return (guarded text, edits). Rejected edits keep the original text."""
    spans = list(pieces) if pieces is not None else piece_spans(original, scores)
    edits = find_edits(original, corrected, scores, spans)
    if not edits:
        return corrected, edits
    s = settings

    if s.max_change_ratio is not None:
        total = max(1, len(tokens(original)))
        changed = sum(max(len(tokens(e.original)), len(tokens(e.corrected))) for e in edits)
        if changed / total > s.max_change_ratio:
            for e in edits:
                e.accepted, e.reason = False, "rewrite"
            return original, edits

    bad: Set[str] = set()
    if s.needs_dictionary:
        if invalid is None:
            raise ValueError("dictionary rules are on but no dictionary was given")
        words = [clean(t) for e in edits for t in tokens(e.original) + tokens(e.corrected)]
        bad = invalid([w for w in words if w])

    for e in edits:
        old = [clean(t) for t in tokens(e.original) if clean(t)]
        new = [clean(t) for t in tokens(e.corrected) if clean(t)]
        # an edit that straddles two pieces is only as trusted as the less sure of them
        seen = [spans[k][2] for k in range(max(e.piece, 0), min(e.last_piece, len(spans) - 1) + 1)
                if spans[k][2] is not None] if e.piece >= 0 else []
        sc = min(seen) if seen else None
        if s.skip_edge_only and old == new:
            e.accepted, e.reason = False, "edge_only"
        elif s.min_score is not None and sc is not None and sc < s.min_score:
            e.accepted, e.reason = False, "low_confidence"
        elif s.protect and any(e.start < pe and ps < max(e.end, e.start + 1) for ps, pe in protected):
            e.accepted, e.reason = False, "protected"
        elif s.require_valid_new and any(w in bad for w in new):
            e.accepted, e.reason = False, "new_not_a_word"
        elif s.reject_valid_swap and old and new and not any(w in bad for w in old + new):
            e.accepted, e.reason = False, "valid_swap"

    a, b = tokens(original), tokens(corrected)
    out, k = [], 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append("".join(a[i1:i2]))
            continue
        e = edits[k]   # find_edits lists the non-equal opcodes in this same order
        k += 1
        out.append("".join(b[j1:j2]) if e.accepted else "".join(a[i1:i2]))
    return "".join(out), edits
