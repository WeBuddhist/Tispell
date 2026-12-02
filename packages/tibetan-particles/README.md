# tibetan-particles

Fixes wrong Tibetan particles: it swaps a particle for the form the final letter of the syllable before it calls
for. No model and no torch; it uses [Botok](https://github.com/OpenPecha/botok) to find the particles.

```python
from tibetan_particles import fix_particles

fix_particles("བོད་གྱི་སྐད་ཡིག།")        # "བོད་ཀྱི་སྐད་ཡིག།"
fix_particles("ཁྱིམ་ཀྱིས་ལས་ཀ་བྱས།")     # "ཁྱིམ་གྱིས་ལས་ཀ་བྱས།"
fix_particles("ཁོང་བསྡད་སོ།")            # "ཁོང་བསྡད་དོ།"
```

It only swaps a particle for another form of itself. Nothing is inserted or deleted, and text that is already
right comes back unchanged.

## Install

    pip install tibetan_particles-0.2.0-py3-none-any.whl

or from GitHub:

    pip install "git+https://github.com/tenzinyonten/TiSpell.git@particles-and-guards#subdirectory=packages/tibetan-particles"

or from a checkout, `pip install -e .`. It needs Python 3.9 or later and installs Botok. Botok downloads its
dictionary data (about 13 MB) the first time it runs.

## Fix a book (.txt)

    tibetan-particles book.txt

This reads `book.txt` (UTF-8) line by line and writes the fixed text to `book.fixed.txt` next to it. The original is
never changed, blank lines and line endings are kept, and it prints a summary, for example
`book.txt: 12408 lines, 87 swaps, 3 skipped as protected`.

    tibetan-particles book.txt -o fixed/book.txt --report changes.tsv

| Option | Meaning |
|---|---|
| `-o FILE` | where to write the fixed text |
| `--report FILE` | a TSV of every swap (line, offset, found, expected) and every swap left alone inside a mantra or quotation |
| `--groups RULE ...` | run only these rules, for example `--groups genitive quote`; the default is all of them |
| `--no-protect` | also change mantras and quotations; by default they are left alone |
| `--no-botok` | use the plain string rule instead of Botok (genitive, quote and inclusive rules only) |

`python -m tibetan_particles book.txt` does the same. It handles about 35,000 characters per second, so a book of a million characters takes under a minute.

## Fix text in Python

```python
from tibetan_particles import fix_particles

fixed = fix_particles(text)
```

To get the list of changes instead, use `particle_edits(text)`, which returns `[Edit(start, end, found, expected)]`, or
`fix_with_report(text, protect=True)`, which returns the fixed text, the swaps made and the swaps skipped inside a
mantra or quotation. All three take `groups=[...]` (rule names from `tibetan_particles.GROUPS`) and
`use_botok=False` for the plain string rule. A missing Botok tokenizer raises an error unless you ask for that.

