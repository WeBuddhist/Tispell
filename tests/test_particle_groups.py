"""particle_groups: which rules step 4 runs, set from config, CLI or API."""
import unittest
from unittest import mock

from tests.stub import C, fake_model
from tibetan_particles import GROUPS
from tibetan_spellcheck.config import Settings

QUOTE_WRONG = "ཁྱོད་ཀྱི་མིང་ཅི་ཡིན་ཅེས་དྲིས།"      # ན -> ཞེས
QUOTE_FIXED = "ཁྱོད་ཀྱི་མིང་ཅི་ཡིན་ཞེས་དྲིས།"


class TestSettings(unittest.TestCase):
    def test_default_is_every_rule(self):
        self.assertEqual(Settings().particle_groups, tuple(g for g in GROUPS if g != "connective"))

    def test_a_list_is_accepted_and_stored_as_a_tuple(self):
        self.assertEqual(Settings(particle_groups=["genitive", "quote"]).particle_groups, ("genitive", "quote"))

    def test_unknown_empty_or_non_list_values_are_rejected(self):
        for bad in (["la-don"], [], "genitive", None, 3):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Settings(particle_groups=bad)


class TestPipeline(unittest.TestCase):
    @mock.patch.object(C, "generate_batch", fake_model)
    def test_quote_rule_swaps(self):
        d = C.correct_detailed([QUOTE_WRONG], fix_particles=True)[0]
        self.assertEqual(d["corrected"], QUOTE_FIXED)
        self.assertEqual(d["particles"]["groups"], [g for g in GROUPS if g != "connective"])
        # the stub model also breaks ཀྱི on purpose, and the genitive rule puts it back
        self.assertEqual([(e["found"], e["expected"]) for e in d["particles"]["applied"]],
                         [("གྱི", "ཀྱི"), ("ཅེས", "ཞེས")])

    @mock.patch.object(C, "generate_batch", fake_model)
    def test_a_shorter_list_runs_only_those_rules(self):
        got = C.correct([QUOTE_WRONG], fix_particles=True, particle_groups=["genitive"])[0]
        self.assertEqual(got, "ཁྱོད་ཀྱི་མིང་ཅི་ཡིན་ཅེས་དྲིས།")

    @mock.patch.object(C, "generate_batch", fake_model)
    def test_correct_passes_the_groups_through(self):
        got = C.correct([QUOTE_WRONG], fix_particles=True, particle_groups=["genitive", "quote"])[0]
        self.assertEqual(got, QUOTE_FIXED)

    @mock.patch.object(C, "active_backend", lambda: None)
    @mock.patch.object(C, "generate_batch", fake_model)
    def test_regex_backend_skips_the_rules_that_need_botok(self):
        d = C.correct_detailed([QUOTE_WRONG], fix_particles=True, particles_backend="regex")[0]
        self.assertEqual(d["corrected"], QUOTE_FIXED)

    @mock.patch.object(C, "generate_batch", fake_model)
    def test_particles_off_means_no_groups_run(self):
        d = C.correct_detailed([QUOTE_WRONG])[0]
        self.assertEqual(d["particles"]["backend"], "off")


if __name__ == "__main__":
    unittest.main()
