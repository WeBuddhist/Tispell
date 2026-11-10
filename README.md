# tibetan-spellcheck

Tibetan spell checker built on [BDRC/tibetan-byt5-v12b](https://huggingface.co/BDRC/tibetan-byt5-v12b).
One model load, three ways in: Python, command line, REST API.

The model is private. Set `HF_TOKEN` before the first run. The tokenizer is
loaded from `google/byt5-small`. CUDA is used when available.

## Repository layout

This repository holds two Python packages:

| Package | Path | What it is |
|---|---|---|
| `tibetan-spellcheck` | `tibetan_spellcheck/` | The model pipeline: ByT5 correction, CLI, REST API |
| `tibetan-particles` | `packages/tibetan-particles/` | A separate package: a rule that fixes wrong genitive and agentive particles. No model, no torch. See its [README](packages/tibetan-particles/README.md). |

| `tibetan-particles` (Rust) | `packages/tibetan-particles-rs/` | The same rule in Rust, using botok-rs, with Python bindings (`tibetan_particles_rs`). See its [README](packages/tibetan-particles-rs/README.md). |

`tibetan-spellcheck` depends on the Python `tibetan-particles`. The rule package can also be installed and used on its own.
The Rust crate is a second implementation of the same rule. On 7,678 test sentences (clean and with wrong particles) its
edits and output were identical to the Python package's, and it ran about 4–5 times faster than Python on the rule
itself. Most of the speed-up in the whole pipeline comes from using botok-rs instead of Python Botok (about 44 times
faster tokenizing); the rule is a small part of the total time, and the model's own inference is far slower than both.

## Install

    pip install -e packages/tibetan-particles -e .

This installs only the runtime packages and takes torch unpinned, so you get
a build that matches your CUDA. Do not install from `requirements.txt`, it is
the training file and pins `torch==2.4.1+cu118`.

Optional tokenizers for the particle rule (it looks for standalone `PART` tags). Without either,
the same rule runs as a plain string match:

- `pip install -e .[botok]` — Python [botok](https://github.com/OpenPecha/botok)
- `pip install -e .[botok-rs]` — Rust [botok-rs](https://github.com/OpenPecha/botok-rs)
  (needs a Rust toolchain; no PyPI wheel yet)

Default preference when both are installed: `botok-rs`, then Python botok. Override with
`TIBETAN_PARTICLES_TOKENIZER=rs|py|none` (the older name `TISPELL_TOKENIZER` still works).

## Python

    from tibetan_spellcheck import correct
    correct(["ཀ་ཁ།"], add_shad_space=False)

## Command line

    tibetan-spellcheck input.txt -o output.txt
    tibetan-spellcheck --text "ཇི་བཞིན་..."
    tibetan-spellcheck input.txt --add-shad-space
    tibetan-spellcheck input.txt --fix-particles

The input can be any length. Line breaks are kept, so the output has the same
number of lines. A line that fails is copied through unchanged and listed in
the summary. A progress bar shows while it runs.

## REST API

    uvicorn tibetan_spellcheck.api:app --host 0.0.0.0 --port 8000

    curl -X POST localhost:8000/correct -H 'Content-Type: application/json' \
         -d '{"text": "ཀ་ཁ།", "add_shad_space": false, "fix_particles": false}'
    # {"corrected": "..."}

`GET /health` returns the model id and device. The model loads once at startup.

## What correct() does

Each line is split on shad, each piece is corrected on its own (3 beams,
repetition penalty 1.1, `max_new_tokens` = 1.5 times the piece's UTF-8 bytes),
then a small normalizer runs: runs of 3 or more repeated syllables become 2,
and `འཾ` and `འྀ` become `འི`. `add_shad_space` adds one space after a shad
that is directly followed by text. It is off by default.

## Configuration

The generation and step settings (beam width 3, repetition penalty 1.1, the 160-character piece limit, batch
size 32, and the on/off switches) live in one place, `tibetan_spellcheck/config.py`. To change them, copy
[config.yaml](config.yaml) (every value in it is the built-in default) and point to it:

    export TIBETAN_SPELLCHECK_CONFIG=/path/to/config.yaml          # library and REST API
    tibetan-spellcheck input.txt --config /path/to/config.yaml      # command line

A function argument or a command-line flag overrides the file (`--fix-particles` / `--no-fix-particles`). YAML needs
`pip install -e .[yaml]`; a `.json` file needs nothing. An unknown or mistyped setting name is rejected with an error.
`GET /config` shows what the REST server is running with.

## Structured output

`correct_detailed()` (Python), `--json` (CLI) and `"detailed": true` (REST) return the original text, the corrected text,
the exact character spans that changed, what the particle step did, and metadata, instead of just a string:

    from tibetan_spellcheck import correct_detailed
    d = correct_detailed(["བོད་གྱི་སྐད།"], fix_particles=True)[0]
    d["corrected"]                      # the corrected text
    d["edits"]                          # [{"type": "replace", "start": 4, "end": 7, "original": "...", "corrected": "...",
                                        #   "corrected_start": 4, "corrected_end": 7}]   offsets into the whole text
    d["particles"]["triggered"]         # True when step 4 made at least one swap
    d["particles"]["applied"]           # [{"line": 0, "start": 4, "end": 7, "found": "གྱི", "expected": "ཀྱི"}]
    d["particles"]["skipped_protected"] # swaps skipped because they sat in a mantra or a bracket quote
    d["meta"]                           # model, device, tokenizer backend, elapsed_s, lines, failed_lines, chunks, settings

Two coordinate systems are used and are not mixed: `edits` are offsets into the original and the corrected text; the step 4
`applied` / `skipped_protected` offsets are per line, into that line's text before step 4. A line that fails comes back
unchanged and is listed in `meta.failed_lines`. `tibetan-spellcheck input.txt --json` writes `input.corrected.json`;
`--text "..." --json` prints the JSON. The plain output is unchanged.

## Particle post-processing (optional, off by default)

With `fix_particles=True` (Python and REST) or `--fix-particles` (CLI), the output of the model goes through
`tibetan_particles.fix_genitive_particles`. It swaps a wrong ཀྱི / གྱི / གི (or ཀྱིས / གྱིས / གིས) for the form the
final letter of the previous syllable calls for. It only replaces: it never inserts or deletes anything.

Measured on the 3,839 reviewed test sentences with model v12b, it changes correction F1 by +0.002 on real OCR
rows and 0.000 overall, which is inside the noise, and on clean text it alters 0.31% of sentences (some of them
repeated phrases that break the rule on purpose). The model already writes these particles correctly almost every
time, so this is a safety net and is experimental. Details and limits are in the
[package README](packages/tibetan-particles/README.md).

With `protect_spans` on (the default whenever the particle step runs), the step leaves two kinds of text alone: a
clause between shads that is Sanskrit transliteration (a mantra), and text inside a pair of quotation marks (“…”, «…»,
「…」, "…"). The model still corrects those blocks; only the particle rule is kept out. Quotation marked only with
ཞེས / ཅེས, with no bracket, is not detected. Skipped swaps are reported under `particles.skipped_protected`.

Use the rule on its own:

    from tibetan_particles import fix_genitive_particles
    fix_genitive_particles("བོད་གྱི་སྐད་ཡིག།")   # "བོད་ཀྱི་སྐད་ཡིག།"

## Tests

The rule package has its own tests (no model needed):

    cd packages/tibetan-particles
    python -m unittest discover -s tests -v
    TIBETAN_PARTICLES_TOKENIZER=none python -m unittest discover -s tests   # string rule only

They cover the swap rule, hand-written safety sentences, Botok tag pins, the botok-rs offset conversion, and a check
that the package imports without torch. See the package README for what they do not cover.

The pipeline tests need no model or weights (a stand-in model is used). Run them from the repository root with an
environment that has torch and transformers:

    python -m unittest discover -s tests -t .

They check that the defaults are unchanged, that a function argument beats the config file, the JSON output (the reported spans
rebuild the corrected text exactly), protected spans, a failing line, and the CLI.

To list what the rule would change on a file of clean text:

    python scripts/audit_genitive_edits.py --csv clean.csv --column target
