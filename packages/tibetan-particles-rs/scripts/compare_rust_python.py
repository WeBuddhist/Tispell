#!/usr/bin/env python3
"""Run the Rust and the Python implementation on the same sentences and report any difference.

Inputs: every sentence of a CSV column, plus a wrong-particle variant of each sentence (every genitive or
agentive particle replaced by a wrong form), so the swap path is exercised and not only the clean-text path.
Compares, per sentence: the edit list (character offsets) and the fixed text. Python runs with the botok-rs
backend (the same tokenizer as the Rust crate) and, separately, with the regex rule.

  python scripts/compare_rust_python.py --csv ../../../v11_resplit/differing_pairs_reannotated_test.csv
Needs: tibetan_particles (Python package, on PYTHONPATH or installed) and tibetan_particles_rs (maturin develop).
"""
import argparse
import csv
import os
import re
import sys
import time

os.environ.setdefault("TIBETAN_PARTICLES_TOKENIZER", "rs")
import tibetan_particles as py            # noqa: E402
import tibetan_particles_rs as rs         # noqa: E402

WRONG = {"ཀྱི": "གྱི", "གྱི": "གི", "གི": "ཀྱི", "ཀྱིས": "གྱིས", "གྱིས": "གིས", "གིས": "ཀྱིས"}
PART = re.compile(r"(?<=་)(ཀྱིས|གྱིས|གིས|ཀྱི|གྱི|གི)(?=[་།\s]|$)")


def corrupt(text):
    return PART.sub(lambda m: WRONG[m.group(1)], text)


def run(f, texts, **kw):
    t = time.perf_counter()
    out = [f(x, **kw) for x in texts]
    return out, time.perf_counter() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--column", default="target")
    a = ap.parse_args()
    base = [r[a.column] for r in csv.DictReader(open(a.csv, encoding="utf-8-sig")) if r[a.column]]
    texts = base + [corrupt(t) for t in base]
    print(f"{len(texts)} sentences ({len(base)} as given + {len(base)} with wrong particles)")
    print(f"python backend: {py.active_backend()}   rust has_botok: {rs.has_botok()}\n")
    bad = 0
    for label, py_kw, rs_kw in (("botok-rs", dict(use_botok=True), dict(use_botok=True)),
                                ("regex   ", dict(use_botok=False), dict(use_botok=False))):
        # warm-up so tokenizer construction is not timed
        py.fix_genitive_particles(texts[0], **py_kw); rs.fix_genitive_particles(texts[0], **rs_kw)
        py_fix, tp = run(py.fix_genitive_particles, texts, **py_kw)
        rs_fix, tr = run(rs.fix_genitive_particles, texts, **rs_kw)
        py_ed = [[tuple(e) for e in py.genitive_edits(t, **py_kw)] for t in texts]
        rs_ed = [[tuple(e) for e in rs.genitive_edits(t, **rs_kw)] for t in texts]
        d_fix = [i for i, (x, y) in enumerate(zip(py_fix, rs_fix)) if x != y]
        d_ed = [i for i, (x, y) in enumerate(zip(py_ed, rs_ed)) if x != y]
        changed = sum(1 for t, f in zip(texts, rs_fix) if t != f)
        print(f"[{label}] fixed text differs: {len(d_fix)} | edit lists differ: {len(d_ed)} | "
              f"sentences changed by the rule: {changed} | python {tp:.2f}s, rust {tr:.2f}s ({tp / tr:.1f}x)")
        for i in (d_fix + d_ed)[:5]:
            print("   example:", texts[i], "\n     py:", py_ed[i], "\n     rs:", rs_ed[i])
        bad += len(d_fix) + len(d_ed)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
