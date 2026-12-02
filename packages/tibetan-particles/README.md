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

## Use

```python
from tibetan_particles import fix_particles, particle_edits, fix_with_report

fix_particles(text)                      # the fixed text
particle_edits(text)                     # the swaps, as [Edit(start, end, found, expected)]
fix_with_report(text, protect=True)      # Report(text, applied, skipped)
```

| Option | Meaning |
|---|---|
| `groups=["genitive", "quote"]` | run only these rules; the default is all of them (`tibetan_particles.GROUPS`) |
| `protect=True` | leave mantras and quotations alone; the swaps it skipped are in `report.skipped` |
| `use_botok=False` | run a plain string rule instead of Botok, for the genitive, quote and inclusive rules |

Without `use_botok=False`, a missing Botok tokenizer raises an error. Offsets in `Edit` are into the text you passed in.

## More

- [Rules](https://github.com/tenzinyonten/TiSpell/blob/particles-and-guards/packages/tibetan-particles/docs/RULES.md): every rule, its table, and what is never changed
- [Development](https://github.com/tenzinyonten/TiSpell/blob/particles-and-guards/packages/tibetan-particles/docs/DEVELOPMENT.md): tokenizer backends, tests, measured effect
