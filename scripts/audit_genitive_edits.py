#!/usr/bin/env python3
"""Audit what the genitive post-processor changes on clean Tibetan text.

Runs fix_genitive_particles (Botok enabled) over every sentence of a CSV of clean
text and records each sentence it alters, with the exact particle swapped. Use it to
judge whether the edits are real spelling errors or stylistic / classical exceptions.
Nothing is written back to the data.

CSV lookup: --csv, then $TISPELL_CLEAN_CSV, then the standard test files next to the repo.

Usage:
  python scripts/audit_genitive_edits.py
  python scripts/audit_genitive_edits.py --csv clean.csv --column target --out genitive_audit_report.md
"""
import argparse
import csv
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tibetan_spellcheck.particles import fix_genitive_particles, genitive_edits  # noqa: E402
from tibetan_spellcheck.segment import HAS_BOTOK  # noqa: E402

STANDARD_PATHS = [
    ROOT.parent / "v11_resplit" / "differing_pairs_reannotated_test.csv",
    ROOT / "v11_resplit" / "differing_pairs_reannotated_test.csv",
    ROOT.parent / "v12b_resplit" / "differing_pairs.csv",
]
ID_COLUMNS = ("page_id", "id", "segment_idx")


def find_csv(arg):
    for p in ([Path(arg)] if arg else []) + ([Path(os.environ["TISPELL_CLEAN_CSV"])]
                                             if os.environ.get("TISPELL_CLEAN_CSV") else []) + STANDARD_PATHS:
        if p.exists():
            return p
    sys.exit("no CSV found: pass --csv, set TISPELL_CLEAN_CSV, or put the test CSV next to the repo")


def md(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--column", default="target", help="column holding the clean text")
    ap.add_argument("--out", default=str(ROOT / "genitive_audit_report.md"))
    ap.add_argument("--context", type=int, default=14, help="characters of context around a swap")
    ap.add_argument("--no-botok", action="store_true", help="audit the regex fallback instead")
    a = ap.parse_args()
    if not HAS_BOTOK and not a.no_botok:
        sys.exit("Botok is not installed (pip install -e .[botok]); use --no-botok for the regex fallback")
    use_botok = not a.no_botok

    path = find_csv(a.csv)
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if rows and a.column not in rows[0]:
        sys.exit(f"column {a.column!r} not in {path} (columns: {list(rows[0])})")
    id_col = next((c for c in ID_COLUMNS if rows and c in rows[0]), None)

    records = []     # one per altered sentence
    for n, r in enumerate(rows, 1):
        text = r.get(a.column) or ""
        if not text.strip():
            continue
        edits = genitive_edits(text, use_botok)
        if not edits:
            continue
        out = fix_genitive_particles(text, use_botok)
        assert out != text
        records.append(dict(n=n, id=(r.get(id_col) or "") if id_col else "", text=text, out=out, edits=edits))

    evaluated = sum(1 for r in rows if (r.get(a.column) or "").strip())
    unique = len({r.get(a.column) for r in rows if (r.get(a.column) or "").strip()})
    n_edits = sum(len(x["edits"]) for x in records)
    uniq_altered = len({x["text"] for x in records})
    swaps = Counter(f"{e.found}→{e.expected}" for x in records for e in x["edits"])

    def ctx(text, e):
        c = a.context
        return f"{text[max(0, e.start - c):e.start]}[{e.found}→{e.expected}]{text[e.end:e.end + c]}"

    seen = Counter(ctx(x["text"], e) for x in records for e in x["edits"])

    print(f"file: {path}  column: {a.column}  mode: {'Botok' if use_botok else 'regex fallback'}")
    print(f"sentences evaluated: {evaluated:,} ({unique:,} unique)")
    print(f"sentences altered:   {len(records):,} ({len(records) / max(evaluated, 1):.2%}); unique altered sentences {uniq_altered}; swaps {n_edits}")
    print("swaps by type:", ", ".join(f"{k} ×{v}" for k, v in swaps.most_common()))
    rep = sum(1 for v in seen.values() if v > 1)
    print(f"swap contexts that occur more than once: {rep} of {len(seen)} distinct contexts")

    lines = ["# Genitive post-processor audit", "",
             f"- File: `{path}` (column `{a.column}`)",
             f"- Mode: {'Botok' if use_botok else 'regex fallback'}",
             f"- Sentences evaluated: **{evaluated:,}** ({unique:,} unique)",
             f"- Sentences altered: **{len(records):,}** ({len(records) / max(evaluated, 1):.2%}), {uniq_altered} unique, {n_edits} swaps", "",
             "Every sentence here is supposed to be correct text. An edit is a **false positive** unless the "
             "text really has a wrong particle. Repeated contexts usually mean a copied phrase that breaks the "
             "agreement rule on purpose or by tradition.", "",
             "## Swaps by type", "", "| Swap | Count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in swaps.most_common()]
    lines += ["", "## Every edit", "",
              "| # | ID | Swapped token | Context | Times this context occurs | Original | Modified |",
              "|---|---|---|---|---|---|---|"]
    for x in records:
        for e in x["edits"]:
            c = ctx(x["text"], e)
            lines.append(f"| {x['n']} | {md(x['id'])} | {e.found} → {e.expected} | {md(c)} | {seen[c]} | {md(x['text'])} | {md(x['out'])} |")
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
