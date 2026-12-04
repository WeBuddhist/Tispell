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

Other folders:

| Path | What it holds |
|---|---|
| `train.py`, `infer.py`, `option.py`, `metrics.py`, `compute_parameter.py`, `f1_curve.py`, `model/`, `dataloader/` | The original TiSpell training and evaluation code (RoBERTa models); they import each other, so run them from the repository root |
| `app.py` | The local Gradio demo |
| `modal_app.py` | The Modal app: a T4, the weight volume, and the hosted page |
| `scripts/` | One-off tools: dataset preparation (`prepare_tispell_data/`), audits, the guard tuning and scoring scripts |
| `scripts/data_tools/` | Dataset builders and analyses (`build_filtered_set.py`, `datachecker.py`, `noop_baseline.py`, `triage_categories.py`, ...); they read paths relative to the repository root |
| `analysis/` | Notes and generated reports (`analysis/reports/`) |
| `tests/` | The tests for `tibetan_spellcheck` |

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

## Hosted on Modal

`modal_app.py` serves the same checker on a Modal T4 that scales to zero (`min_containers=0`).
Weights are stored on a Volume named `tispell-weights`, so a later cold start reads them from
the volume instead of downloading the model again. The container loads them in float16.
The image pins `transformers==5.17.0`, the version that saved this checkpoint.
One container runs at a time. It stays up for 60 seconds after the last request, and that
idle time is billed. A request over 30,000 characters is rejected. The page is at `/ui`.
`POST /correct` requires a bearer token. Prices are on <https://modal.com/pricing>.

Install the Modal client once (`pip install modal`) and log in once (`modal setup`) if you have not.

Create the secret. `HF_TOKEN` must be able to read the private model `BDRC/tibetan-byt5-v12b`.
`TISPELL_API_TOKEN` is the bearer token. Pick a long random value, for example the output of
`openssl rand -hex 32`.

    modal secret create tispell HF_TOKEN=<huggingface-token> TISPELL_API_TOKEN=<bearer-token>

Create the volume:

    modal volume create tispell-weights

On 4 December 2026, [Modal's pricing page](https://modal.com/pricing) listed a T4 at $0.000150/s
($0.54/hour), CPU at $0.0000131 per core per second, and memory at $0.00000222 per GiB per second.
This app reserves 2 CPU cores and 10 GiB, so a running container is about $0.000198/s
($0.71/hour, about ₹66/hour at ₹93.04 per dollar). The image build below is CPU time, not a GPU.
The first request after deploy starts the T4. The container then stays up for 60 seconds.
One cold request is on the order of a few rupees if startup is about a minute.

Deploy. This builds the image. It does not start a GPU.

    modal deploy modal_app.py

The command prints a base URL. The first request to that URL starts a T4 and loads the weights.

    curl -sS "$URL/health"
    curl -sS -X POST "$URL/correct" \
         -H "Authorization: Bearer $TISPELL_API_TOKEN" \
         -H 'Content-Type: application/json' \
         -d '{"text":"བོད་གྱི་སྐད་ཡིག།","fix_particles":true,"guards":"off","add_shad_space":false}'

The JSON is the structured result (`original`, `corrected`, `edits`, `guards`, `particles`, `meta`)
plus `latency_ms`, `device` and `cold`. `latency_ms` is the correction only.
Open `$URL/ui` in a browser for the page.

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

## Guards (optional, off by default)

The model changes some text that was already right. On the 1,244 already-correct test lines it changed 36% of
them (35.6%), and about half of its edits on real OCR lines are wrong (correction precision 0.52). Guards keep only the
edits the model was confident about and put the rest back to the original text.

    tibetan-spellcheck input.txt --guards balanced     # or strict; also guards="balanced" in Python and REST
    # config.yaml:  guards: "balanced"

For each piece it corrects, the model gives a confidence (its length-normalised beam log-probability). An edit inside a
piece below the cut-off is rejected, along with edits that only add or drop a trailing tsheg or shad, and edits
inside a mantra or a quotation. Each edit is judged on its own, so one rejected edit does not discard the good ones
beside it. `--json` lists every rejected edit under `guards.rejected`, with the text the model wanted.

Measured with `BDRC/tibetan-byt5-v12b` on the frozen test split (895 real OCR lines and 1,244 already-correct
lines). The settings were chosen on the validation split and run once on the test split; the two agree.

| | Edit precision | Edit recall | Already-correct lines changed |
|---|---:|---:|---:|
| `off` (model as released) | 0.520 | 0.286 | 35.6% |
| `balanced` | 0.620 | 0.204 | 16.7% |
| `strict` | 0.706 | 0.153 | 9.1% |

Precision is the share of the model's edits that are right; recall is the share of real errors fixed (syllable-level,
scored as in `scripts/eval/eval_csc.py`). Fewer wrong edits costs real fixes: that trade is the whole choice
between the three. The cut-offs are quantiles of this model's scores, so they apply to v12b only. To re-tune:
`scripts/predict_scored.py` records the scores and `scripts/guard_tune.py`
searches the settings on validation rows.

## Particle post-processing (optional, off by default)

With `fix_particles=True` (Python and REST) or `--fix-particles` (CLI), the output of the model goes through
`tibetan_particles.fix_genitive_particles`. It swaps a wrong ཀྱི / གྱི / གི (or ཀྱིས / གྱིས / གིས) for the form the
final letter of the previous syllable calls for. It only replaces: it never inserts or deletes anything.

Measured on the 3,839 reviewed test sentences with model v12b, it changes correction F1 by +0.002 on real OCR
rows and 0.000 overall, which is inside the noise, and on clean text it alters 0.31% of sentences (some of them
repeated phrases that break the rule on purpose). The model already writes these particles correctly almost every
time, so this is a safety net and is experimental. Details are in the
[rules](packages/tibetan-particles/docs/RULES.md) and [development](packages/tibetan-particles/docs/DEVELOPMENT.md) pages of the package.

`particle_groups` (config), `--particle-groups` (CLI) or `particle_groups` (REST) choose which rules step 4 runs; the
default is `genitive` (with agentive), `quote`, `inclusive`, `ending`, `question`, `ladon` and `converb`; `connective` is also available. The rules and their tables
are in the [rules page](packages/tibetan-particles/docs/RULES.md).

`particles_backend` is `botok` by default: the run stops with an error, before the model loads, if Botok cannot be
loaded. `regex` runs a plain string rule for the genitive, quote and inclusive rules instead. Every detailed result and
`--json` output records the backend that ran (`off`, `botok-py`, `botok-rs` or `regex`) under `particles.backend` and
`meta.particles_backend`.

With `protect_spans` on (the default whenever the particle step runs), the step leaves two kinds of text alone: a
clause between shads that is Sanskrit transliteration (a mantra), and text inside a pair of quotation marks (“…”, «…»,
「…」, "…"). The model still corrects those blocks; only the particle rule is kept out. Quotation marked only with
ཞེས / ཅེས, with no bracket, is not detected. Skipped swaps are reported under `particles.skipped_protected`.

Use the rule on its own:

    from tibetan_particles import fix_particles
    fix_particles("བོད་གྱི་སྐད་ཡིག།")   # "བོད་ཀྱི་སྐད་ཡིག།"

## Tests

The rule package has its own tests (no model needed):

    cd packages/tibetan-particles
    python -m unittest discover -s tests -v
    TIBETAN_PARTICLES_TOKENIZER=none python -m unittest discover -s tests   # string rule only

They cover the swap rule, hand-written safety sentences, Botok tag pins, the botok-rs offset conversion, and a check
that the package imports without torch. The package's [development page](packages/tibetan-particles/docs/DEVELOPMENT.md) lists what each test file checks.

The pipeline tests need no model or weights (a stand-in model is used). Run them from the repository root with an
environment that has torch and transformers:

    python -m unittest discover -s tests -t .

They check that the defaults are unchanged, the guard rules, that a function argument beats the config file, the JSON output (the reported spans
rebuild the corrected text exactly), protected spans, a failing line, and the CLI.

To list what the rule would change on a file of clean text:

    python scripts/audit_genitive_edits.py --csv clean.csv --column target
