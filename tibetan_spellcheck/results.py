"""Structured (delta) output: what changed, where, and what each step did.

Two coordinate systems, kept apart on purpose:

  edits            spans in the ORIGINAL text (start, end) and in the CORRECTED text
                   (corrected_start, corrected_end), as 0-based character offsets into the whole
                   text, lines joined by "\\n". These are what the whole pipeline changed.
  guards.rejected  edits the guard stage put back, per line: offsets into the text the model was
                   given for that line (after step 1, before steps 3 to 5).
  particles.applied / .skipped_protected
                   step 4's swaps, per line. start and end are character offsets into that
                   line's text as it stood BEFORE step 4 (after steps 2 and 3). A later
                   add_shad_space can shift positions in the final text, so these are not offsets
                   into `corrected`.
"""
import difflib
from dataclasses import dataclass, field


@dataclass
class LineResult:
    original: str
    corrected: str
    failed: bool = False
    chunks: int = 0
    step4_applied: list = field(default_factory=list)   # tibetan_particles.Edit
    step4_skipped: list = field(default_factory=list)
    guard_rejected: list = field(default_factory=list)   # guards.Edit the guard stage put back


def diff_edits(original, corrected, a_offset=0, b_offset=0):
    """Character-level changes between two strings as a list of dicts."""
    out = []
    sm = difflib.SequenceMatcher(None, original, corrected, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        out.append({"type": {"replace": "replace", "delete": "delete", "insert": "insert"}[tag],
                    "start": a_offset + i1, "end": a_offset + i2, "original": original[i1:i2],
                    "corrected_start": b_offset + j1, "corrected_end": b_offset + j2,
                    "corrected": corrected[j1:j2]})
    return out


def _edit_dict(line, e):
    return {"line": line, "start": e.start, "end": e.end, "found": e.found, "expected": e.expected}


def build_detail(line_results, settings, meta):
    """One text (its lines, in order) -> the structured result dict."""
    edits, applied, skipped, failed, rejected = [], [], [], [], []
    a_off = b_off = 0
    for n, r in enumerate(line_results):
        edits += diff_edits(r.original, r.corrected, a_off, b_off)
        applied += [_edit_dict(n, e) for e in r.step4_applied]
        skipped += [_edit_dict(n, e) for e in r.step4_skipped]
        rejected += [{"line": n, "start": e.start, "end": e.end, "original": e.original,
                      "model_wanted": e.corrected, "reason": e.reason} for e in r.guard_rejected]
        if r.failed:
            failed.append(n)
        a_off += len(r.original) + 1
        b_off += len(r.corrected) + 1
    original = "\n".join(r.original for r in line_results)
    corrected = "\n".join(r.corrected for r in line_results)
    return {
        "original": original,
        "corrected": corrected,
        "changed": original != corrected,
        "edits": edits,
        "guards": {"preset": settings.guards, "rejected": rejected},
        "particles": {
            "enabled": settings.fix_particles,
            "backend": meta.get("particles_backend"),
            "groups": list(settings.particle_groups),
            "protect_spans": settings.protect_spans,
            "triggered": bool(applied),
            "applied": applied,
            "skipped_protected": skipped,
        },
        "meta": {**meta, "lines": len(line_results), "failed_lines": failed,
                 "chunks": sum(r.chunks for r in line_results), "settings": settings.to_dict()},
    }
