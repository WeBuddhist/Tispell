# Development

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
| `test_cli.py` | the command line: output name, line endings kept, the input never changed, the report file, `--no-protect`, a refusal to overwrite the input |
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
