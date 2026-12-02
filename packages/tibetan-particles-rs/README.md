# tibetan-particles (Rust)

Rust implementation of [`tibetan-particles`](../tibetan-particles/README.md): a replacement-only fixer for
wrong Tibetan genitive and agentive particles (ཀྱི གྱི གི and ཀྱིས གྱིས གིས). It uses
[botok-rs](https://github.com/OpenPecha/botok-rs) to find particles, and falls back to a regex when botok-rs
or its dictionary is not available. Python bindings are included (`import tibetan_particles_rs`).

The rule, its guarantees and its measured effect are described in the Python package's [rules](../tibetan-particles/docs/RULES.md) and [development](../tibetan-particles/docs/DEVELOPMENT.md) pages. This crate
implements the genitive and agentive rule and the same API for it. The Python package stays as the reference implementation.

## Build

botok-rs has no crates.io release, so the crate builds against a checkout of it:

    git clone https://github.com/OpenPecha/botok-rs ../../.deps/botok-rs
    cargo test                                   # Rust tests
    pip install maturin && maturin develop --release   # Python bindings (`python` feature)

The first use of the tokenizer downloads botok-rs's default dictionary pack, as botok-rs itself does.

## Use

Rust:

    use tibetan_particles::{fix_genitive_particles, genitive_edits};
    fix_genitive_particles("བོད་གྱི་སྐད་ཡིག།", None)?;     // "བོད་ཀྱི་སྐད་ཡིག།"
    genitive_edits("བོད་གྱི་སྐད་ཡིག།", None)?;            // [Edit { start: 4, end: 7, found: "གྱི", expected: "ཀྱི" }]

Python:

    import tibetan_particles_rs as r
    r.fix_genitive_particles("བོད་གྱི་སྐད་ཡིག།")           # "བོད་ཀྱི་སྐད་ཡིག།"
    r.genitive_edits("བོད་གྱི་སྐད་ཡིག།")                  # [(4, 7, 'གྱི', 'ཀྱི')]

`use_botok`: `None` uses botok-rs when it works and the regex otherwise, `True` requires botok-rs (an error if it
is unavailable), `False` forces the regex. Edit offsets are character indices, not bytes, the same as in the
Python package.

## Tests

`cargo test` runs `tests/rules.rs`: ports of the Python cases (one fix per final-letter group, clean text,
12 safety sentences, replacement-only, whitelist, shad/space, empty input) in regex mode and, when the dictionary
is available, in botok-rs mode. `tests/adversarial.rs` runs the 46 adversarial and realistic snippets shared with the Python suite
(`../tibetan-particles/tests/data/adversarial_cases.tsv`). `scripts/compare_rust_python.py` runs the Rust and Python implementations on the
same sentences and reports any difference.
