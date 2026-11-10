# tibetan-particles

Replacement-only fixer for wrong Tibetan genitive and agentive particles
(ཀྱི གྱི གི and ཀྱིས གྱིས གིས). No model and no torch: it is a rule that runs on text,
optionally using [Botok](https://github.com/OpenPecha/botok) to find particles.

## The rule

The form of the particle is decided by the final letter of the syllable before it:

| Final letter | Genitive | Agentive |
|---|---|---|
| ག ང | གི | གིས |
| ད བ ས | ཀྱི | ཀྱིས |
| ན མ ར ལ | གྱི | གྱིས |

Guarantees, each covered by a test:

- **Replacement only.** An existing particle is swapped for another particle. A particle is never
  inserted or deleted, and nothing else in the text changes.
- **One-letter syllables never decide.** ང་ ག་ མ་ have no suffix, so they are skipped.
- **Ambiguous particles are left alone** (ལ དུ ཏུ ར, and so on).
- **Protected words.** Anything overlapping the whitelist (ཤིན་ཏུ, ཀུན་ཏུ, རྟག་ཏུ, ཡོངས་སུ, རབ་ཏུ,
  མངོན་སུམ) is left alone.
- **A shad or space before the particle blocks the swap.**

## Install

    pip install -e .                 # no dependencies: uses a plain string rule
    pip install -e .[botok]          # Python botok
    pip install -e .[botok-rs]       # Rust botok-rs (needs a Rust toolchain; no PyPI wheel yet)

## Use

    from tibetan_particles import fix_genitive_particles, genitive_edits

    genitive_edits("བོད་གྱི་སྐད་ཡིག།")        # [Edit(start=4, end=7, found='གྱི', expected='ཀྱི')]
    fix_genitive_particles("བོད་གྱི་སྐད་ཡིག།") # "བོད་ཀྱི་སྐད་ཡིག།"

`use_botok=None` (default) uses Botok when available, `True` requires it, `False` forces the string rule.

### Reporting and protected spans

    from tibetan_particles import fix_with_report, protected_spans

    r = fix_with_report(text, protect=True)   # Report(text, applied, skipped)
    protected_spans(text)                      # [Span(start, end, kind)], kind is "mantra" or "quote"

`fix_with_report` returns the fixed text, the swaps it made (`applied`) and the swaps it skipped because they fall
in a protected span (`skipped`). A protected span is a clause between shads that is Sanskrit transliteration (at least
two syllables with a mark only Sanskrit uses, or one that opens with ཨོཾ) or text between a matching pair of quotation
marks. This is deliberately conservative. Quotation marked only with ཞེས / ཅེས, with no bracket, is not detected.
With `protect=False` (the default) the output equals `fix_genitive_particles`. The Rust crate does not implement span
protection; the filter works on the edits either implementation returns.

## Tokenizer backends

With Botok, a token is edited only if Botok tags it `PART` and it directly follows a word token, so a
syllable inside a longer word is not mistaken for a particle. Without Botok the same rule runs as a regex.

Choice of backend: env `TIBETAN_PARTICLES_TOKENIZER` (older name `TISPELL_TOKENIZER`) = `rs | py | none`.
Otherwise `botok_rs` if installed, then Python botok, then none. botok-rs reports byte offsets; they are
converted to character offsets, and if offsets do not line up with the text the rule falls back to the
string version instead of guessing.

## Tests

    python -m unittest discover -s tests -v                       # default backend
    TIBETAN_PARTICLES_TOKENIZER=py   python -m unittest discover -s tests
    TIBETAN_PARTICLES_TOKENIZER=none python -m unittest discover -s tests   # string rule only
    TIBETAN_PARTICLES_TOKENIZER=rs   python -m unittest discover -s tests   # needs botok-rs

| File | Checks |
|---|---|
| `test_particles.py` | wrong forms are swapped (one case per final-letter group, plus agentive); correct text is unchanged; exact edit offsets; whitelist; never inserts or deletes; shad or space blocks the swap; empty and non-Tibetan input; Botok vs string-rule behaviour; fallback when Botok is missing |
| `test_traps.py` | 12 hand-written sentences, mostly controls that must come out unchanged, plus real mismatches that must be fixed |
| `test_botok_pins.py` | regression pins on Python botok's `PART` tags (a tripwire for botok upgrades) |
| `test_segment_botok_rs.py` | botok-rs byte-to-character offset conversion (skipped when not installed) |
| `test_adversarial_ambiguities.py` | 46 text snippets in 9 categories (negation མ་, la-don ར ལ དུ ཏུ, connectives ཞིང ཅིང ཤིང, compound words, quotation markers ཅེས ཞེས, པའི contractions, mantras, plus 9 realistic multi-clause sentences in `long_clauses` and `honorific_nominal`, which are regression cases and not traps), kept in `tests/data/adversarial_cases.tsv`. Each must come back unchanged. The Rust crate tests the same file. One documented known false positive is marked `expectedFailure`. |
| `test_protect.py` | protected spans: a mantra clause and a bracket quote are detected and kept out of the swap, prose outside them is still fixed, `fix_with_report` equals `fix_genitive_particles` when protection is off |
| `test_package.py` | importing the package loads no torch or transformers; public API names exist |

Optional false-positive check: `TISPELL_CLEAN_CSV=clean.csv` (a CSV with a `target` column) fails if more than
1% of clean lines are altered.

### What the tests do not cover

- **The adversarial set is mostly a regression guard, not a strong discriminator.** The rule only ever edits six
  particle forms (ཀྱི གྱི གི ཀྱིས གྱིས གིས), so snippets about མ་, ཞིང, ཅེས and so on are safe for almost any rule. A naive
  rule (no one-letter-syllable check, no whitelist) changes only 2 of the original 37 adversarial snippets, both one-letter-syllable cases. The
  harder cases are real text where a correct particle breaks the agreement rule on purpose; the only one we have
  is the repeated phrase `རྐྱེན་ཀྱིས`, kept as a known false positive. More such sentences from a Tibetan reader
  would make the suite stronger.

- No coverage measurement yet and no CI.
- The sentence sets are small and hand-picked. The false-positive check needs your own clean text.
- Botok tags are pinned only for Python botok 1.1.6. The Rust tags differ from it (see below).

## Measured effect (not a guarantee)

On the 3,839 reviewed test sentences of the Tibetan spell-check project, with Python botok:

- On clean target text it altered 12 sentences (0.31%). Five of the swaps are one repeated phrase
  (`རྐྱེན་ཀྱིས`) that breaks the rule on purpose, so these are false positives to expect.
- Applied to the spell-check model's own output (v12b) it changed 13 sentences and moved correction F1 by
  +0.002 on real OCR rows and 0.000 overall, which is inside the noise. The model already writes these
  particles correctly almost every time, so this fixer is a safety net for weaker models, not an accuracy gain.
- botok-rs and Python botok tag particles differently on 206 of the 3,839 lines (botok-rs adds extra `PART`
  tags such as འོ་ སོ་ ངོ་), but the fixer's output was identical on all 3,839 lines.
