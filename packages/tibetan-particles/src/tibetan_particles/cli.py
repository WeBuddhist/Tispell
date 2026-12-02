"""Command line: fix the particles in a text file, line by line.

    tibetan-particles book.txt                       # writes book.fixed.txt
    tibetan-particles book.txt -o out.txt --report changes.tsv
    python -m tibetan_particles book.txt
"""
import argparse
import csv
import sys
from pathlib import Path

from .particles import fix_with_report
from .rules import GROUPS


def build_parser():
    p = argparse.ArgumentParser(prog="tibetan-particles", description="Fix wrong Tibetan particles in a text file.")
    p.add_argument("input", help="the .txt file to fix (UTF-8)")
    p.add_argument("-o", "--output", help="where to write the fixed text (default: <input>.fixed.txt next to it)")
    p.add_argument("--report", metavar="FILE", help="write every swap, and every swap skipped as protected, to this TSV file")
    p.add_argument("--groups", nargs="+", choices=GROUPS, metavar="RULE",
                   help="rules to run (default: all): " + " ".join(GROUPS))
    p.add_argument("--no-protect", action="store_true",
                   help="also change mantras and quotations (by default they are left alone)")
    p.add_argument("--no-botok", action="store_true",
                   help="use the plain string rule instead of Botok (genitive, quote and inclusive rules only)")
    return p


def main(argv=None):
    p = build_parser()
    a = p.parse_args(argv)
    src = Path(a.input)
    if not src.is_file():
        p.error(f"no such file: {src}")
    out = Path(a.output) if a.output else src.with_name(src.stem + ".fixed" + src.suffix)
    if out.resolve() == src.resolve():
        p.error("the output file would overwrite the input; give a different -o")

    lines = swaps = skipped = 0
    rows = []
    try:
        with open(src, encoding="utf-8", newline="") as f_in, open(out, "w", encoding="utf-8", newline="") as f_out:
            for line in iter(f_in.readline, ""):
                body = line.rstrip("\r\n")
                ending = line[len(body):]
                lines += 1
                if not body.strip():
                    f_out.write(line)
                    continue
                r = fix_with_report(body, use_botok=False if a.no_botok else None,
                                    protect=not a.no_protect, groups=a.groups)
                f_out.write(r.text + ending)
                swaps += len(r.applied)
                skipped += len(r.skipped)
                if a.report:
                    rows += [(lines, e.start, e.found, e.expected, "applied") for e in r.applied]
                    rows += [(lines, e.start, e.found, e.expected, "skipped_protected") for e in r.skipped]
    except RuntimeError as e:
        out.unlink(missing_ok=True)
        print(f"error: {e}", file=sys.stderr)
        return 1
    if a.report:
        with open(a.report, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["line", "offset", "found", "expected", "status"])
            w.writerows(rows)
    print(f"{src.name}: {lines} lines, {swaps} swaps, {skipped} skipped as protected -> {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
