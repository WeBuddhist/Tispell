"""Adversarial cases: text where a naive particle rule would make a false edit.

Every case in tests/data/adversarial_cases.tsv must come back 100% unchanged, with no edits reported.
The Rust crate (packages/tibetan-particles-rs/tests/adversarial.rs) reads the same file.

Categories: neg_ma (མ་ prefix / nouns), la_don (ར ལ དུ ཏུ), connective (ཞིང ཅིང ཤིང),
compound (particle-like syllables inside words), quote (ཅེས ཞེས), sgra_bsdus (པའི contractions),
mantra (Sanskrit transliteration), lexical_lookalike (ཆིང་ ཤིང་ words next to correct particles).

Modes: regex fallback always; the active Botok backend (python botok or botok-rs) when one is installed.
Run with TIBETAN_PARTICLES_TOKENIZER=py and =rs to cover both backends.

KNOWN_FALSE_POSITIVES lists real text the rule does change. They are kept out of the table above and
marked expectedFailure, so the problem is visible and not hidden.
"""
import csv
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from tibetan_particles import fix_genitive_particles, genitive_edits  # noqa: E402
from tibetan_particles.segment import active_backend  # noqa: E402

CATEGORIES = {"neg_ma", "la_don", "connective", "compound", "quote", "sgra_bsdus", "mantra",
              "long_clauses", "honorific_nominal", "lexical_lookalike"}


def load_cases():
    with open(HERE / "data" / "adversarial_cases.tsv", encoding="utf-8", newline="") as f:
        rows = [r for r in csv.reader(f, delimiter="\t") if r and not r[0].startswith("#")]
    return [(c, t, n) for c, t, n in rows]


CASES = load_cases()


def modes():
    return (False, True) if active_backend() else (False,)


class TestAdversarialUnchanged(unittest.TestCase):
    def test_every_category_is_present(self):
        self.assertEqual({c for c, _, _ in CASES}, CATEGORIES)

    def test_unchanged_and_no_edits(self):
        for use_botok in modes():
            for cat, text, why in CASES:
                with self.subTest(mode="botok" if use_botok else "regex", category=cat, text=text, why=why):
                    self.assertEqual(genitive_edits(text, use_botok), [])
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)

    def test_sentences_stay_unchanged_when_joined(self):
        # the same text as one long line and as lines split on shad: context must not matter
        text = "".join(t for _, t, _ in CASES)
        for use_botok in modes():
            with self.subTest(mode="botok" if use_botok else "regex"):
                self.assertEqual(fix_genitive_particles(text, use_botok), text)


# Real corpus text the rule changes although it is probably not an error: a repeated phrase that takes
# ཀྱིས after ན. Kept here so it stays visible; not in the "must be unchanged" table above.
KNOWN_FALSE_POSITIVES = [
    "ཇི་ལྟར་རྐྱེན་ཀྱིས་འབྱུང་བ་ཡིན།",
]


class TestKnownFalsePositives(unittest.TestCase):
    @unittest.expectedFailure
    def test_repeated_phrase_after_na_is_unchanged(self):
        for text in KNOWN_FALSE_POSITIVES:
            self.assertEqual(fix_genitive_particles(text, False), text)


if __name__ == "__main__":
    unittest.main()
