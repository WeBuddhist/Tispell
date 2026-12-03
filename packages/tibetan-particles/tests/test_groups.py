"""The particle rules (genitive, quote, inclusive, ending, question): each swaps wrong forms and leaves the rest."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tibetan_particles import (DEFAULT_GROUPS, GROUPS, GROUPS_NEED_BOTOK,  # noqa: E402
                               fix_genitive_particles, fix_with_report, genitive_edits)
from tibetan_particles.segment import active_backend  # noqa: E402

# (group, wrong, expected)
FIXES = [
    ("quote", "ཁྱོད་ཀྱི་མིང་ཅི་ཡིན་ཅེས་དྲིས།", "ཁྱོད་ཀྱི་མིང་ཅི་ཡིན་ཞེས་དྲིས།"),     # ན -> ཞེས
    ("quote", "ཁོང་གིས་ཡིག་ཞེས་སྨྲས།", "ཁོང་གིས་ཡིག་ཅེས་སྨྲས།"),                  # ག -> ཅེས
    ("inclusive", "ཁོང་ཀྱང་སོང་།", "ཁོང་ཡང་སོང་།"),                              # ང -> ཡང
    ("inclusive", "ཡིག་ཡང་བཀླགས།", "ཡིག་ཀྱང་བཀླགས།"),                           # ག -> ཀྱང
]

# Already right, or a letter the table does not decide: must come back unchanged in every mode.
UNCHANGED = [
    ("quote", "ཁོང་གིས་ལས་ཀ་བྱས་ཞེས་སྨྲས།"),             # ས -> ཞེས, already right
    ("quote", "ཡིག་ཅེས་བྱ་བ་དེ་མཐོང་།"),                 # ཅེས་བྱ་བ་ is a word
    ("quote", "ཡིན། ཅེས་དྲིས།"),                          # a shad before the marker blocks the swap
    ("quote", "ཡུལ་ཅེས་སྨྲས།"),                            # ལ is not in the table
    ("inclusive", "བཀྲ་ཤིས་ཀྱང་སོང་།"),                    # ས is not in the table (86% only)
    ("inclusive", "ཆོས་ཡང་བཤད།"),                          # ས: left alone
    ("inclusive", "ང་ཀྱང་སོང་།"),                          # one-letter syllable never decides
    ("inclusive", "ཁོང་ཡང་སོང་།"),                         # already right
]


def modes():
    return (False, True) if active_backend() else (False,)


class TestGroups(unittest.TestCase):
    def test_default_runs_every_rule(self):
        self.assertEqual(DEFAULT_GROUPS, GROUPS)
        for _, wrong, expected in FIXES:
            for use_botok in modes():
                self.assertEqual(fix_genitive_particles(wrong, use_botok), expected)

    def test_wrong_forms_are_swapped_by_group(self):
        for group, wrong, expected in FIXES:
            for use_botok in modes():
                with self.subTest(group=group, use_botok=use_botok, text=wrong):
                    self.assertEqual(fix_genitive_particles(wrong, use_botok, groups=[group]), expected)
                    self.assertEqual(genitive_edits(expected, use_botok, groups=[group]), [])

    def test_text_that_is_right_or_undecided_is_unchanged(self):
        for group, text in UNCHANGED:
            for use_botok in modes():
                with self.subTest(group=group, use_botok=use_botok, text=text):
                    self.assertEqual(fix_genitive_particles(text, use_botok, groups=[group]), text)

    def test_all_groups_together_match_each_group_alone(self):
        text = "ཁོང་ཀྱང་ཁྱོད་གྱི་མིང་ཅི་ཡིན་ཅེས་དྲིས།"
        for use_botok in modes():
            both = fix_genitive_particles(text, use_botok, groups=["genitive", "quote", "inclusive"])
            self.assertEqual(both, "ཁོང་ཡང་ཁྱོད་ཀྱི་མིང་ཅི་ཡིན་ཞེས་དྲིས།")

    def test_unknown_group_is_an_error(self):
        with self.assertRaises(ValueError):
            genitive_edits("ཁོང་ཀྱང་སོང་།", False, groups=["la-don"])

    def test_protected_spans_apply_to_every_group(self):
        text = "ཨོཾ་ཁོང་ཀྱང་པདྨ་ཧཱུྃ། ཁོང་ཀྱང་སོང་།"
        r = fix_with_report(text, use_botok=False, protect=True, groups=["inclusive"])
        self.assertEqual(len(r.skipped), 1)
        self.assertEqual(len(r.applied), 1)
        self.assertEqual(r.text, "ཨོཾ་ཁོང་ཀྱང་པདྨ་ཧཱུྃ། ཁོང་ཡང་སོང་།")

    def test_never_inserts_or_deletes(self):
        for group, wrong, _ in FIXES:
            out = fix_genitive_particles(wrong, False, groups=[group])
            self.assertEqual(wrong.count("་"), out.count("་"))
            self.assertEqual(wrong.count("།"), out.count("།"))


# Groups that need Botok: wrong form -> expected, then text that must stay.
BOTOK_FIXES = [
    ("ending", "ཁོང་བསྡད་སོ།", "ཁོང་བསྡད་དོ།"),            # ད -> དོ
    ("ending", "ཁོང་ཕྱིན་དོ།", "ཁོང་ཕྱིན་ནོ།"),             # ན -> ནོ
    ("ending", "ཁོང་བཤག་སོ།", "ཁོང་བཤག་གོ།"),             # ག -> གོ
    ("ending", "ཁོང་བསྒྲུབ་སོ།", "ཁོང་བསྒྲུབ་བོ།"),         # བ -> བོ
    ("ending", "ཁོང་བསམ་སོ།", "ཁོང་བསམ་མོ།"),             # མ -> མོ
    ("ending", "ཁོང་འགྱུར་སོ།", "ཁོང་འགྱུར་རོ།"),           # ར -> རོ
    ("ending", "ཁོང་གསལ་སོ།", "ཁོང་གསལ་ལོ།"),             # ལ -> ལོ
    ("ending", "ཁོང་གསུང་དོ།", "ཁོང་གསུང་ངོ།"),             # ང -> ངོ
    ("ladon", "ཁོང་ཚིག་དུ་འགྲོ།", "ཁོང་ཚིག་ཏུ་འགྲོ།"),       # ག -> ཏུ
    ("ladon", "ཁོང་དོན་ཏུ་འགྲོ།", "ཁོང་དོན་དུ་འགྲོ།"),         # ན -> དུ
    ("ladon", "ཁོང་ཡུལ་ཏུ་འགྲོ།", "ཁོང་ཡུལ་དུ་འགྲོ།"),         # ལ -> དུ
    ("ladon", "ཁོང་ཕྱོགས་དུ་བལྟས།", "ཁོང་ཕྱོགས་སུ་བལྟས།"),    # ས -> སུ
    ("ladon", "ཁོང་ཕྱི་རོལ་ཏུ་འགྲོ།", "ཁོང་ཕྱི་རོལ་དུ་འགྲོ།"),  # only ཕ་རོལ་ཏུ is protected, not every རོལ་ཏུ
    ("ladon", "ཁོང་མངོན་ཏུ་བལྟས།", "ཁོང་མངོན་དུ་བལྟས།"),      # ན -> དུ
    ("ladon", "ཁོང་ཕྱོགས་ཏུ་བལྟས།", "ཁོང་ཕྱོགས་སུ་བལྟས།"),    # ས -> སུ
    ("connective", "བྱས་སྟེ་སོང་།", "བྱས་ཏེ་སོང་།"),          # ས -> ཏེ
    ("connective", "ཁོང་ཚིག་ཏེ་སོང་།", "ཁོང་ཚིག་སྟེ་སོང་།"),    # ག -> སྟེ
    ("converb", "ཁོང་ཀློག་ཤིང་བསྡད།", "ཁོང་ཀློག་ཅིང་བསྡད།"),  # ག -> ཅིང
    ("converb", "ཁོང་གསུངས་ཅིང་བཞུགས།", "ཁོང་གསུངས་ཤིང་བཞུགས།"),  # ས -> ཤིང
    ("question", "ཡོད་འམ།", "ཡོད་དམ།"),                    # ད -> དམ
    ("question", "གཟིགས་འམ།", "གཟིགས་སམ།"),                # ས -> སམ
    ("question", "ཡིན་འམ།", "ཡིན་ནམ།"),                    # ན -> ནམ
]
BOTOK_UNCHANGED = [
    ("ending", "ཁོང་ཕྱིན་ནོ།"),                 # already right
    ("ending", "ཁོང་བསྡད་དོ་སོང་།"),              # not the last syllable before a shad
    ("ending", "རྒྱལ་མོ་དེ་སོང་།"),               # རྒྱལ་མོ་ is a word, not an ending particle
    ("ending", "ཁོང་བསྡད།"),                     # no ending particle
    ("question", "ཡིན་ནམ།"),                    # already right
    ("question", "ཡོད་དམ།"),                    # already right
    ("question", "གཟིགས་སམ།"),                  # already right
    ("ending", "ཁོང་གསུང་ངོ།"),                  # already right
    ("ladon", "ཁོང་དོན་དུ་འགྲོ།"),                 # already right
    ("ladon", "ཁོང་ཀུན་ཏུ་འགྲོ།"),                 # protected word
    ("ladon", "ཕ་རོལ་ཏུ་ཕྱིན་པ།"),                  # protected word
    ("converb", "ཁོང་ཕྱིན་ཅིང་བསྡད།"),              # ན has no rule: ཅིང and ཞིང both occur
    ("ladon", "ཁོང་ཚིག་ཏུ་འགྲོ།"),                # already right
    ("ladon", "ཡུལ་ལ་འགྲོ།"),                     # ལ is a free la-don, never swapped
    ("ladon", "ཁོང་ཕྱོགས་སུ་བལྟས།"),               # already right
    ("ladon", "ཡོངས་སུ་རྫོགས།"),                   # protected word
    ("ladon", "སུ་ཡིན་ཞེས་དྲིས།"),                  # སུ here is "who"
    ("ladon", "ཁོང་ཚིག་སུ་འགྲོ།"),                  # an existing སུ is never rewritten
    ("ladon", "གང་ཟག་སུ་ལའང་འགྲོ།"),                # སུ as "who" after a noun
    ("connective", "བྱས་ཏེ་སོང་།"),                # already right
    ("connective", "ཆོས་དེ་མཐོང་།"),               # དེ here is "that", not a particle
    ("converb", "ཁོང་ཀློག་ཅིང་བསྡད།"),             # already right
    ("converb", "ཞིང་ཁ་ནང་དུ།"),                  # ཞིང is "field"
    ("question", "ནམ་མཁའ་ཆེ།"),                 # ནམ་མཁའ་ is a word
    ("question", "ཟ་གམ།"),                       # ག is not in the table
]


# ཞིང is "field" as often as it is the converb, and Botok never tags it as a particle: it is never swapped
# for ཅིང or ཤིང, whatever letter comes before it.
ZHING = ["ཁོང་གསུངས་ཞིང་བསྡད།", "ཁོང་བསྡད་ཞིང་བསྡད།", "ཁོང་ཕྱིན་ཞིང་བསྡད།", "ཁོང་ཀློག་ཞིང་བསྡད།",
         "ཁོང་བསྒྲུབ་ཞིང་བསྡད།", "ཞིང་ཁའི་ལོ་ཏོག་བསྡུས།", "ཞིང་པ་ཁོང་ནི་ཡོད།"]


@unittest.skipUnless(active_backend(), "needs Botok")
class TestZhingIsNeverSwapped(unittest.TestCase):
    def test_zhing_stays(self):
        for text in ZHING:
            with self.subTest(text=text):
                self.assertEqual(fix_genitive_particles(text, True), text)
                self.assertEqual(genitive_edits(text, True, groups=["converb"]), [])


@unittest.skipUnless(active_backend(), "needs Botok")
class TestBotokOnlyGroups(unittest.TestCase):
    def test_group_names(self):
        self.assertEqual(GROUPS_NEED_BOTOK, {"ending", "question", "ladon", "connective", "converb"})
        self.assertTrue(GROUPS_NEED_BOTOK <= set(GROUPS))

    def test_wrong_forms_are_swapped(self):
        for group, wrong, expected in BOTOK_FIXES:
            with self.subTest(group=group, text=wrong):
                self.assertEqual(fix_genitive_particles(wrong, True, groups=[group]), expected)
                self.assertEqual(genitive_edits(expected, True, groups=[group]), [])

    def test_text_that_is_right_or_not_a_particle_is_unchanged(self):
        for group, text in BOTOK_UNCHANGED:
            with self.subTest(group=group, text=text):
                self.assertEqual(fix_genitive_particles(text, True, groups=[group]), text)

    def test_regex_only_mode_refuses_these_groups(self):
        for group in GROUPS_NEED_BOTOK:
            with self.assertRaises(ValueError):
                genitive_edits("ཁོང་བསྡད་སོ།", False, groups=[group])

    def test_default_runs_them_with_botok(self):
        for _, wrong, expected in BOTOK_FIXES:
            self.assertEqual(fix_genitive_particles(wrong, True), expected)

    def test_default_without_botok_runs_the_string_rules_only(self):
        for _, wrong, _ in BOTOK_FIXES:
            self.assertEqual(fix_genitive_particles(wrong, False), wrong)


# Particles with one spelling, and groups that depend on meaning: no rule touches them.
UNTOUCHED = [
    "བདག་དང་ཁྱོད།", "ཆོས་དང་དོན།", "འདི་ལས་ལྷག་པ།", "བོད་ལས་སླེབས།", "བདག་ནི་འདིར་ཡོད།", "ལམ་ནི་རིང་པོ།",
    "ལྷ་ས་ར་ཕྱིན།", "ཕྱོགས་སུ་བལྟས།",                      # la-don ར སུ
    "ཁྱིམ་ལ་སོང་།", "ཡུལ་དུ་ཕྱིན།", "ལམ་ཏུ་འགྲོ།",            # la-don ལ དུ ཏུ
    "དེ་ནས་འགྲོ།", "བཤད་དེ་སོང་།",                          # connective དེ
    "བཤད་ཏེ་སོང་།",                                         # connective ཏེ after a letter with no rule
    "ཁོང་འགྲོ་ཞིང་བསྡད།", "ཁོང་ཀློག་ཅིང་བསྡད།", "ཁོང་བསམ་ཤིང་བསྡད།",   # converbs ཞིང ཅིང ཤིང
    "ཤིང་གི་ཡལ་ག་ལ་བྱ་བབས།", "ཞིང་ཁ་ནང་དུ།",                # ཤིང tree, ཞིང field
    "ཁོང་ཕྱིན་ཡང་མ་གོ།", "ཁོང་ཕྱིན་ཀྱང་མ་གོ།",                # inclusive after ན: both forms are used
    "སློབ་མ་ཡི་དེབ།", "སློབ་མའི་དེབ།",                      # ཡི and འི after a vowel
]


class TestUntouched(unittest.TestCase):
    def test_fixed_spelling_and_meaning_dependent_particles_are_never_changed(self):
        for text in UNTOUCHED:
            for use_botok in modes():
                with self.subTest(use_botok=use_botok, text=text):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text)


if __name__ == "__main__":
    unittest.main()
