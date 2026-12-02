# tibetan-particles

Fixes wrong Tibetan particles: genitive and agentive, quote markers, inclusive, ending, question, la-don,
connective and converb particles. It is a rule that runs on text: no model and no torch. It uses
[Botok](https://github.com/OpenPecha/botok) to tell a particle from a syllable inside a word.

```python
from tibetan_particles import fix_particles

fix_particles("བོད་གྱི་སྐད་ཡིག།")        # "བོད་ཀྱི་སྐད་ཡིག།"      (ད calls for ཀྱི)
fix_particles("ཁྱིམ་ཀྱིས་ལས་ཀ་བྱས།")     # "ཁྱིམ་གྱིས་ལས་ཀ་བྱས།"   (མ calls for གྱིས)
fix_particles("ཁོང་བསྡད་སོ།")            # "ཁོང་བསྡད་དོ།"          (ད calls for དོ)
```

A particle only ever swaps for another form of the same particle. Nothing is inserted or deleted, and text
that is already right comes back unchanged.

## Install

    pip install tibetan_particles-0.2.0-py3-none-any.whl

or from GitHub:

    pip install "git+https://github.com/tenzinyonten/TiSpell.git@particles-and-guards#subdirectory=packages/tibetan-particles"

or from a checkout, `pip install -e .`. It needs Python 3.9 or later and installs Botok. Botok downloads its
dictionary data (about 13 MB) the first time it runs. With a Rust toolchain, `pip install -e .[botok-rs]` adds the
Rust tokenizer, which is used first when it is present.

## The rules

The form of a particle is decided by the final letter of the syllable before it.

| Rule | Forms | Final letter of the syllable before → form |
|---|---|---|
| `genitive` | ཀྱི གྱི གི and ཀྱིས གྱིས གིས | ག ང → གི, གིས · ད བ ས → ཀྱི, ཀྱིས · ན མ ར ལ → གྱི, གྱིས |
| `quote` | ཅེས ཞེས | ག ད → ཅེས · ང ན མ ར ས → ཞེས |
| `inclusive` | ཀྱང ཡང | ག → ཀྱང · ང མ → ཡང |
| `ending` | གོ དོ ནོ བོ མོ རོ ལོ སོ | the form that repeats the letter (ག→གོ, ད→དོ, ན→ནོ, བ→བོ, མ→མོ, ར→རོ, ལ→ལོ, ས→སོ); only the last syllable before a shad |
| `question` | ནམ (also looks for འམ གམ ཏམ) | ན ས ད → ནམ |
| `ladon` | དུ ཏུ (and སུ after ས) | ག བ → ཏུ · ང ད ར མ → དུ · ས → སུ |
| `connective` | ཏེ སྟེ (also looks for དེ) | ས ན ར ལ → ཏེ · ང ག བ → སྟེ |
| `converb` | ཅིང ཤིང | ས → ཤིང · ད ན ག བ → ཅིང |

The tables hold the final letters where at least 95% of the corrected lines of the Tibetan spell-check corpus use
the form (for the rules that need Botok, counted over the syllables Botok tags as particles, at least 50 of them per
letter). Other letters, syllables after a vowel and one-letter syllables never decide a form. The free variants
ལ ར and an existing སུ (la-don), ཡི and འི (after a vowel) and the particles with one spelling (དང ལས ནི) have nothing to
enforce, so they are never changed.

Guarantees, each covered by a test:

- **Replacement only.** An existing particle is swapped for another form of itself. A particle is never inserted or
  deleted, and nothing else in the text changes.
- **Only standalone particles.** A syllable is touched only if Botok tags it as a particle that directly follows a
  word token, so a syllable inside a longer word (མོ in རྒྱལ་མོ་, ནམ in ནམ་མཁའ་, ཅེས in ཅེས་བྱ་བ་, དེ meaning "that", ཞིང meaning "field") is left alone.
- **One-letter syllables never decide.** ང་ ག་ མ་ ཨ་ have no suffix, so they are skipped.
- **Ambiguous particles are left alone** (ལ དུ ཏུ ར, and so on).
- **Protected words.** Anything overlapping the whitelist (ཤིན་ཏུ, ཀུན་ཏུ, རྟག་ཏུ, ཡོངས་སུ, རབ་ཏུ, མངོན་སུམ) is
  left alone.
- **A shad or space before the particle blocks the swap.**

## Functions

| Call | Returns |
|---|---|
| `fix_particles(text, use_botok=None, groups=None)` | the fixed text |
| `particle_edits(text, use_botok=None, groups=None)` | the swaps it would make, as `Edit(start, end, found, expected)`; offsets are into `text` |
| `fix_with_report(text, use_botok=None, protect=False, groups=None)` | `Report(text, applied, skipped)` |
| `protected_spans(text)` | `[Span(start, end, kind)]`, kind is `"mantra"` or `"quote"` |

`groups` is a list of rule names from `tibetan_particles.GROUPS`; the default runs all of them.
`fix_genitive_particles` and `genitive_edits` are earlier names for `fix_particles` and `particle_edits` and still work.

`use_botok`: `None` or `True` uses Botok and raises an error if no Botok tokenizer is active. `False` runs a plain
string rule for the `genitive`, `quote` and `inclusive` rules, for a machine without Botok; asking for any of the other
rules with `use_botok=False` raises an error.

### Protected spans

    from tibetan_particles import fix_with_report

    r = fix_with_report(text, protect=True)
    r.text, r.applied, r.skipped

With `protect=True`, swaps that fall inside a mantra or a quotation are skipped and listed in `skipped`, so a
caller can show them instead of applying them. A mantra is a clause between shads that is Sanskrit
transliteration: at least two syllables with a mark only Sanskrit uses, or one that opens with ཨོཾ. A quotation is text
between a matching pair of quotation marks (“…” ‘…’ «…» 「…」 『…』 "…" ༺…༻). Detection is deliberately
conservative, and quotation marked only with ཞེས / ཅེས and no bracket is not detected. With `protect=False`
(the default) the output equals `fix_particles`.

## Tokenizer backends

Choice of backend: the environment variable `TIBETAN_PARTICLES_TOKENIZER` (older name `TISPELL_TOKENIZER`) set to
`rs`, `py` or `none`. Otherwise `botok_rs` if installed, then Python botok. botok-rs reports byte offsets; they are
converted to character offsets, and a text whose offsets do not line up raises an error instead of guessing.
`tibetan_particles.active_backend()` returns `"rs"`, `"py"` or `None`.

The Rust crate in `../tibetan-particles-rs` implements the genitive and agentive rule and reads the same adversarial
test file. It does not implement span protection; the `protect` filter works on the edits either implementation
returns.

## Tests

    python -m unittest discover -s tests -v                       # default backend
    TIBETAN_PARTICLES_TOKENIZER=py   python -m unittest discover -s tests
    TIBETAN_PARTICLES_TOKENIZER=none python -m unittest discover -s tests   # string rule only
    TIBETAN_PARTICLES_TOKENIZER=rs   python -m unittest discover -s tests   # needs botok-rs

| File | Checks |
|---|---|
| `test_particles.py` | wrong forms are swapped (each final-letter group, agentive, and a ཆིང་ word); correct text is unchanged; exact edit offsets; whitelist; never inserts or deletes; shad or space blocks the swap; empty and non-Tibetan input; Botok vs string-rule behaviour; the error when Botok is missing |
| `test_groups.py` | each rule: wrong forms are swapped, right forms and look-alikes (ཅེས་བྱ་བ་, རྒྱལ་མོ་, ནམ་མཁའ་) are not; `ending`, `question`, `ladon`, `connective` and `converb` refuse to run without Botok; protected spans apply to every rule |
| `test_traps.py` | 12 hand-written sentences, mostly controls that must come out unchanged, plus real mismatches that must be fixed |
| `test_botok_pins.py` | regression pins on Python botok's `PART` tags (a tripwire for botok upgrades) |
| `test_segment_botok_rs.py` | botok-rs byte-to-character offset conversion (skipped when not installed) |
| `test_adversarial_ambiguities.py` | 55 snippets in 10 categories from `tests/data/adversarial_cases.tsv`, each of which must come back unchanged under every rule: negation མ་, la-don ར ལ དུ ཏུ, connectives ཞིང ཅིང ཤིང, compound words, quotation markers ཅེས ཞེས, པའི contractions, mantras, ཆིང་ and ཤིང་ look-alikes, and realistic multi-clause and honorific sentences. One documented false positive, the repeated phrase `རྐྱེན་ཀྱིས`, is marked `expectedFailure` |
| `test_protect.py` | a mantra clause and a bracket quote are detected and kept out of the swap, prose outside them is still fixed, `fix_with_report` equals `fix_particles` when protection is off |
| `test_package.py` | importing the package loads no torch or transformers; public API names exist |

Optional false-positive check: `TISPELL_CLEAN_CSV=clean.csv` (a CSV with a `target` column) fails if more than
1% of clean lines are altered.

## Measured effect

On the 3,839 reviewed test sentences of the Tibetan spell-check project, with Python botok, genitive and agentive rule:

- On clean target text it altered 12 sentences (0.31%). Five of the swaps are one repeated phrase
  (`རྐྱེན་ཀྱིས`) that breaks the rule on purpose.
- Applied to the spell-check model's own output (v12b) it changed 13 sentences and moved correction F1 by
  +0.002 on real OCR rows and 0.000 overall, which is inside the noise. The model already writes these
  particles correctly almost every time, so this fixer is a safety net for weaker models, not an accuracy gain.
- botok-rs and Python botok tag particles differently on 206 of the 3,839 lines (botok-rs adds extra `PART`
  tags such as འོ་ སོ་ ངོ་), but the fixer's output was identical on all 3,839 lines.

On 19,381 corrected lines the other seven rules altered at most 0.09% of lines with Botok (quote 9, inclusive 3, ending 1,
question 0, ladon 17, connective 18, converb 5). They are a safety net in the same way.
