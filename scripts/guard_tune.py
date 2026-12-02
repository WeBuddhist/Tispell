#!/usr/bin/env python3
"""Tune the guard rules on validation rows, then report once on the test rows.

Input: the CSV from scripts/eval/predict_scored.py with columns source, target, prediction,
scores, split (val|test) and kind (real|identical).

For each rule combination it reports, per split:
  real rows       correction precision / recall / F1 (syllable edits, as in eval_csc.py)
  identical rows  over-edit rate: share of already-correct lines that were changed at all

Choose the loosest combination that meets the target on VAL, then run --final with that choice
to see the TEST numbers. Test rows are never used to choose.

    python3 scripts/guard_tune.py --pred guard_pred.csv --dictionary ../hunspell-bo/bo
    python3 scripts/guard_tune.py --pred guard_pred.csv --dictionary ../hunspell-bo/bo \
        --final --min-score -0.01 --skip-edge-only --protect
"""
import argparse
import itertools
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages" / "tibetan-particles" / "src"))


TSHEG = "་"


class eval_csc:
    """Syllable-level edit scoring, the same definition as the parent repository's
    scripts/eval/eval_csc.py: an edit is a syllable position where the text differs from the
    source; it is correct when the model's value equals the gold value there."""

    @staticmethod
    def _syl(t):
        return [x for x in t.split(TSHEG) if x] if isinstance(t, str) else []

    @staticmethod
    def _edits(source, target):
        from difflib import SequenceMatcher
        s, t, out = eval_csc._syl(source), eval_csc._syl(target), []
        for op, i1, i2, j1, j2 in SequenceMatcher(None, s, t).get_opcodes():
            if op == "replace":
                out += [(i1 + k, t[j1 + k] if j1 + k < j2 else "") for k in range(max(i2 - i1, j2 - j1))]
            elif op == "delete":
                out += [(i, "") for i in range(i1, i2)]
            elif op == "insert":
                out.append((i1, TSHEG.join(t[j1:j2])))
        return out

    @staticmethod
    def edit_sets(source, target, pred):
        gold = dict(eval_csc._edits(source, target))
        got = dict(eval_csc._edits(source, pred))
        return set(gold), set(got), sum(1 for i in set(got) & set(gold) if got[i] == gold[i])

    @staticmethod
    def prf(tp, fp, fn):
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def load_modules():
    import importlib.util
    spec = importlib.util.spec_from_file_location("guards", ROOT / "tibetan_spellcheck" / "guards.py")
    guards = importlib.util.module_from_spec(spec)
    sys.modules["guards"] = guards
    spec.loader.exec_module(guards)
    return guards, eval_csc


def run_rows(df, st, guards, invalid, protected_fn):
    out = []
    for r in df.itertuples():
        scores = json.loads(r.scores) if isinstance(r.scores, str) else []
        prot = protected_fn(r.source) if st.protect else ()
        text, _ = guards.apply_guards(r.source, r.prediction, scores, st, invalid, prot)
        out.append(text)
    return out


def measure(df, guarded, eval_csc):
    real = df.kind.values == "real"
    tp = fp = fn = 0
    for src, tgt, pred in zip(df.source[real], df.target[real], pd.Series(guarded)[real].values):
        gold, got, ok = eval_csc.edit_sets(src, tgt, pred)
        tp += ok
        fp += len(got) - ok
        fn += len(gold) - ok
    p, r, f = eval_csc.prf(tp, fp, fn)
    ident = ~real
    changed = sum(1 for s, g in zip(df.source[ident], pd.Series(guarded)[ident].values) if s != g)
    over = changed / max(1, ident.sum())
    return {"P": p, "R": r, "F1": f, "over_edit": over, "n_real": int(real.sum()), "n_ident": int(ident.sum())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True)
    ap.add_argument("--dictionary", required=True, help="hunspell-bo/bo (path without extension)")
    ap.add_argument("--final", action="store_true", help="score TEST with the settings given below")
    ap.add_argument("--min-score", type=float)
    ap.add_argument("--skip-edge-only", action="store_true")
    ap.add_argument("--protect", action="store_true")
    ap.add_argument("--reject-valid-swap", action="store_true")
    ap.add_argument("--require-valid-new", action="store_true")
    ap.add_argument("--max-change-ratio", type=float)
    a = ap.parse_args()

    guards, eval_csc = load_modules()
    from tibetan_particles import protected_spans
    invalid = guards.make_invalid_fn(a.dictionary)
    from functools import lru_cache
    protected_fn = lru_cache(maxsize=None)(lambda t: tuple((s.start, s.end) for s in protected_spans(t)))

    df = pd.read_csv(a.pred, encoding="utf-8-sig")
    df["prediction"] = df.prediction.fillna("").astype(str)

    if a.final:
        st = guards.GuardSettings(a.min_score, a.skip_edge_only, a.protect, a.reject_valid_swap,
                                  a.require_valid_new, a.max_change_ratio)
        for split in ("val", "test"):
            d = df[df.split == split].reset_index(drop=True)
            base = measure(d, d.prediction.tolist(), eval_csc)
            got = measure(d, run_rows(d, st, guards, invalid, protected_fn), eval_csc)
            print(split, "no guards:", {k: round(v, 3) for k, v in base.items()})
            print(split, "guarded  :", {k: round(v, 3) for k, v in got.items()})
        print("settings:", st.to_dict())
        return

    val = df[df.split == "val"].reset_index(drop=True)
    piece_scores = [s for js in val.scores for s in json.loads(js)]
    qs = pd.Series(piece_scores).quantile([0.05, 0.10, 0.20, 0.35]).round(4).tolist()
    print("confidence cut-offs tried (piece score quantiles 5/10/20/35%):", qs)
    rows = []
    grid = itertools.product([None] + qs, [False, True], [False, True], [False, True], [False, True],
                             [None, 0.3, 0.5])
    for ms, edge, prot, vswap, vnew, mcr in grid:
        st = guards.GuardSettings(ms, edge, prot, vswap, vnew, mcr)
        m = measure(val, run_rows(val, st, guards, invalid, protected_fn), eval_csc)
        rows.append({**st.to_dict(), **m})
    res = pd.DataFrame(rows).sort_values(["over_edit", "F1"], ascending=[True, False])
    out = Path(a.pred).with_name("guard_grid_val.csv")
    res.to_csv(out, index=False)
    pd.set_option("display.width", 200)
    print(res.head(25).round(3).to_string(index=False))
    print("wrote", out)


if __name__ == "__main__":
    main()
