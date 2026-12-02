"""Tests for the genitive/agentive post-processor (tibetan_particles/particles.py).

Run:  python -m unittest discover -s tests -v     (or: python -m pytest tests)

Botok-specific tests are skipped when Botok is not installed. The optional
false-positive test reads clean Tibetan text from a CSV with a `target` column:
    TISPELL_CLEAN_CSV=/path/to/clean.csv python -m unittest discover -s tests -v
"""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tibetan_particles import particles  # noqa: E402
from tibetan_particles.particles import (AGENTIVE, GENITIVE, SAFE_WHITELIST,  # noqa: E402
                                          fix_genitive_particles, genitive_edits)
from tibetan_particles.segment import active_backend  # noqa: E402

# (wrong, expected): one case per final-letter group, plus the agentive forms
FIXES = [
    ("ཡིག་གྱི་ནང་ན།", "ཡིག་གི་ནང་ན།"),                  # ག -> གི
    ("ཁང་ཀྱི་ནང་ན།", "ཁང་གི་ནང་ན།"),                    # ང -> གི
    ("ཕོ་བྲང་གྱི་ནང་ན།", "ཕོ་བྲང་གི་ནང་ན།"),             # ང -> གི
    ("ཐམས་ཅད་གི་དོན་དུ།", "ཐམས་ཅད་ཀྱི་དོན་དུ།"),         # ད -> ཀྱི
    ("ཆོས་གྱི་སྒོ་ཡིན།", "ཆོས་ཀྱི་སྒོ་ཡིན།"),             # ས -> ཀྱི
    ("ཡུལ་ཀྱི་མི་མང་།", "ཡུལ་གྱི་མི་མང་།"),               # ལ -> གྱི
    ("མིག་གྱི་ཤེས་པ་ཡིན།", "མིག་གི་ཤེས་པ་ཡིན།"),         # ག -> གི
    ("ཁྱིམ་ཀྱིས་ལས་ཀ་བྱས།", "ཁྱིམ་གྱིས་ལས་ཀ་བྱས།"),      # agentive, མ -> གྱིས
    ("ཆིང་གི་རིགས་དང་ཆིང་གྱིས་བཟོས་པའི་སྨན།", "ཆིང་གི་རིགས་དང་ཆིང་གིས་བཟོས་པའི་སྨན།"),   # ང -> གིས after a ཆིང་ word
]

# Text that must come back unchanged
CLEAN = [
    "ཤིན་ཏུ་ཡག་པོ་དང་ཀུན་ཏུ་བཟང་པོ།",
    "རྟག་ཏུ་རབ་ཏུ་ཡོངས་སུ་མངོན་སུམ།",
    "མིག་གི་ཤེས་པ་ཡིན།",
    "ཁྱིམ་གྱིས་ལས་ཀ་བྱས།",
    "ཡུལ་དུ་ཕྱིན།",                 # terminative: left to the model
    "ཁྱིམ་ལ་སོང་།",                  # la-don: left to the model
    "ང་ཀྱི་ཡུལ་དུ་མ་གྱི།",          # one-letter syllable, and དུ་མ་ is one word
    "ཁང་པར་འགྲོ།",
]


def modes():
    return (False, True) if active_backend() else (False,)


class TestFixes(unittest.TestCase):
    def test_wrong_forms_are_swapped(self):
        for use_botok in modes():
            for wrong, expected in FIXES:
                with self.subTest(use_botok=use_botok, text=wrong):
                    self.assertEqual(fix_genitive_particles(wrong, use_botok), expected)

    def test_clean_text_is_unchanged(self):
        for use_botok in modes():
            for text in CLEAN:
                with self.subTest(use_botok=use_botok, text=text):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)

    def test_already_correct_forms_are_not_flagged(self):
        for use_botok in modes():
            for _, expected in FIXES:
                with self.subTest(use_botok=use_botok, text=expected):
                    self.assertEqual(genitive_edits(expected, use_botok), [])

    def test_mismatches_are_flagged_with_exact_offsets(self):
        for use_botok in modes():
            for wrong, expected in FIXES:
                with self.subTest(use_botok=use_botok, text=wrong):
                    edits = genitive_edits(wrong, use_botok)
                    self.assertEqual(len(edits), 1)
                    e = edits[0]
                    self.assertEqual(wrong[e.start:e.end], e.found)
                    self.assertNotEqual(e.found, e.expected)
                    self.assertEqual(wrong[:e.start] + e.expected + wrong[e.end:], expected)


class TestSafety(unittest.TestCase):
    def test_whitelist_words_are_untouched(self):
        for use_botok in modes():
            for w in SAFE_WHITELIST:
                text = f"བྱ་{w}་བཟང་།"
                with self.subTest(use_botok=use_botok, word=w):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)

    def test_particle_touching_a_whitelist_word_is_untouched(self):
        # མངོན་སུམ་གི: the suffix rule alone would ask for གྱི, but the match overlaps the whitelist
        for use_botok in modes():
            text = "མངོན་སུམ་གི་ཤེས་པ།"
            with self.subTest(use_botok=use_botok):
                self.assertEqual(fix_genitive_particles(text, use_botok), text)

    def test_replacement_only_never_inserts_or_deletes(self):
        for use_botok in modes():
            for wrong, _ in FIXES + [(c, c) for c in CLEAN]:
                out = fix_genitive_particles(wrong, use_botok)
                a, b = wrong.split("་"), out.split("་")
                with self.subTest(use_botok=use_botok, text=wrong):
                    self.assertEqual(len(a), len(b))
                    for x, y in zip(a, b):
                        if x != y:
                            self.assertIn(re.sub("།.*$", "", x), GENITIVE | AGENTIVE)
                            self.assertIn(re.sub("།.*$", "", y), GENITIVE | AGENTIVE)

    def test_missing_particle_is_never_inserted(self):
        for use_botok in modes():
            for text in ("ཁང་ནང་ན།", "ཡིག་ཚང་ཡིན།", "མིག་ཤེས་པ་ཡིན།"):
                with self.subTest(use_botok=use_botok, text=text):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)

    def test_shad_or_space_before_the_particle_blocks_the_swap(self):
        for use_botok in modes():
            for text in ("ཡིག། གྱི་ནང་ན།", "ཡིག་ གྱི་ནང་ན།"):
                with self.subTest(use_botok=use_botok, text=text):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)

    def test_empty_and_non_tibetan_text(self):
        for use_botok in modes():
            for text in ("", "abc 123", "།།"):
                with self.subTest(use_botok=use_botok, text=text):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)


@unittest.skipUnless(active_backend(), "no botok backend active")
class TestBotok(unittest.TestCase):
    def test_particle_chains_are_left_alone(self):
        # ནས་ and ཀྱང་ are particles themselves; the regex would swap the genitive after them, Botok does not
        text = "ཅི་ནས་ཀྱང་གྱིས་ཞེས་བྱ།"
        self.assertEqual(fix_genitive_particles(text, use_botok=True), text)

    def test_botok_never_edits_more_than_the_regex_on_the_cases(self):
        for text, _ in FIXES:
            self.assertLessEqual(len(genitive_edits(text, True)), len(genitive_edits(text, False)))

    def test_use_botok_true_without_botok_raises(self):
        with mock.patch.object(particles, "tokenize", return_value=None):
            with self.assertRaises(RuntimeError):
                fix_genitive_particles("ཡིག་གྱི་ནང་ན།", use_botok=True)


class TestBotokIsRequired(unittest.TestCase):
    def test_default_raises_when_no_botok_tokenizer_is_active(self):
        with mock.patch.object(particles, "active_backend", return_value=None):
            for call in (fix_genitive_particles, genitive_edits):
                with self.assertRaisesRegex(RuntimeError, "Botok"):
                    call(FIXES[0][0])

    def test_string_rule_is_still_available_on_request(self):
        with mock.patch.object(particles, "active_backend", return_value=None):
            for wrong, expected in FIXES:
                with self.subTest(text=wrong):
                    self.assertEqual(fix_genitive_particles(wrong, False), expected)
            for text in CLEAN:
                with self.subTest(text=text):
                    self.assertEqual(fix_genitive_particles(text, False), text)


class TestCleanTextFalsePositives(unittest.TestCase):
    """Optional: correct text must come out (almost) unchanged. Some correct-looking text does
    break the agreement rule on purpose (repeated classical phrases), so this is a rate check."""

    def test_false_positive_rate_on_clean_text(self):
        path = os.environ.get("TISPELL_CLEAN_CSV")
        if not path or not os.path.exists(path):
            self.skipTest("set TISPELL_CLEAN_CSV to a CSV with a `target` column of clean text")
        import csv
        with open(path, encoding="utf-8-sig", newline="") as f:
            texts = [r["target"] for r in csv.DictReader(f) if r.get("target")][:3000]
        for use_botok in modes():
            changed = sum(fix_genitive_particles(t, use_botok) != t for t in texts)
            with self.subTest(use_botok=use_botok):
                self.assertLessEqual(changed / len(texts), 0.01, f"{changed} of {len(texts)} clean lines altered")


if __name__ == "__main__":
    unittest.main(verbosity=2)
