"""tibetan-spellcheck: correct a text file or a string with the v12b model."""
import argparse
import contextlib
import json
import sys
import time
from pathlib import Path

from tqdm import tqdm

from .config import load_settings
from .correct import (CHUNKS, correct, correct_detailed, correct_lines_detailed, detail_meta, require_particle_backend,
                      resolve_settings)
from .model import DEVICE, get_model
from .results import build_detail


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="tibetan-spellcheck",
                                description="Tibetan spell checker (BDRC/tibetan-byt5-v12b).")
    p.add_argument("input", nargs="?", type=Path, help="input .txt file")
    p.add_argument("-o", "--output", type=Path,
                   help="output file (default: <input>.corrected.txt, or .corrected.json with --json)")
    p.add_argument("--text", help="correct this string and print the result")
    p.add_argument("--config", type=Path,
                   help="settings file (YAML or JSON); default: $TIBETAN_SPELLCHECK_CONFIG, else built-in")
    p.add_argument("--json", action="store_true",
                   help="output a structured result (original, corrected, changed spans, step 4 "
                        "edits, metadata) instead of plain text")
    # None means "not given": the config file (or the built-in default) decides
    p.add_argument("--add-shad-space", action=argparse.BooleanOptionalAction, default=None,
                   help="add a space after a shad when text follows it")
    p.add_argument("--fix-particles", action=argparse.BooleanOptionalAction, default=None,
                   help="fix genitive/agentive particles by the preceding letter (experimental)")
    p.add_argument("--protect-spans", action=argparse.BooleanOptionalAction, default=None,
                   help="with --fix-particles, leave mantra clauses and bracket quotes alone")
    p.add_argument("--guards", choices=("off", "balanced", "strict"), default=None,
                   help="reject edits the model was not confident about: balanced or strict "
                        "(default: off, or the config file)")
    p.add_argument("--particles-backend", choices=("botok", "regex"), default=None,
                   help="botok stops with an error if Botok cannot load; regex runs the plain string rule "
                        "for the genitive, quote and inclusive rules (default: botok, or the config file)")
    p.add_argument("--particle-groups", nargs="+", default=None, metavar="GROUP",
                   help="with --fix-particles, which rules to run: genitive quote inclusive ending question ladon connective converb "
                        "(default: all, or the config file)")
    p.add_argument("--batch-size", type=int, default=None,
                   help="chunks per generate() call (1 gives the unbatched result)")
    args = p.parse_args(argv)
    if (args.input is None) == (args.text is None):
        p.error("give either an input file or --text")
    return args


def main(argv=None):
    args = parse_args(argv)
    settings = resolve_settings(
        load_settings(args.config) if args.config else None, add_shad_space=args.add_shad_space,
        fix_particles=args.fix_particles, protect_spans=args.protect_spans,
        guards=args.guards, particles_backend=args.particles_backend, particle_groups=args.particle_groups,
        batch_size=args.batch_size)
    require_particle_backend(settings)   # fail before the model loads
    get_model()

    if args.text is not None:
        # Botok prints a version warning to stdout on first load. Keep stdout clean so the output
        # is exactly the result (valid JSON with --json).
        with contextlib.redirect_stdout(sys.stderr):
            if args.json:
                result = json.dumps(correct_detailed([args.text], settings=settings)[0],
                                    ensure_ascii=False, indent=2)
            else:
                result = correct([args.text], settings=settings)[0]
        print(result)
        return 0

    raw = args.input.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        print("[warn] input is not valid UTF-8, bad bytes replaced", file=sys.stderr)
        text = raw.decode("utf-8", errors="replace")

    lines = text.split("\n")
    start = time.time()
    with tqdm(desc="chunks", unit="chunk") as bar:
        bar.total = sum(1 for l in lines for part in CHUNKS.findall(l) if part.strip())
        results, bad = correct_lines_detailed(lines, progress=bar.update, settings=settings)
    out = [r.corrected for r in results]
    failed = [n + 1 for n in bad]
    for n in failed[:10]:
        print(f"[warn] line {n} failed, kept as is", file=sys.stderr)
    elapsed = time.time() - start

    if args.json:
        dest = args.output or args.input.with_suffix(".corrected.json")
        detail = build_detail(results, settings, detail_meta(settings, elapsed))
        dest.write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        dest = args.output or args.input.with_suffix(".corrected.txt")
        dest.write_text("\n".join(out), encoding="utf-8")

    changed = sum(1 for a, b in zip(lines, out) if a != b)
    print(f"device: {DEVICE}, batch size: {settings.batch_size}")
    print(f"lines: {len(lines)} in, {len(out)} out")
    print(f"changed: {changed}, failed: {len(failed)}"
          + (f" (lines {failed[:10]}{'...' if len(failed) > 10 else ''})" if failed else ""))
    print(f"time: {elapsed:.1f}s")
    print(f"wrote {dest}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
