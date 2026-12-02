"""The guard stage: each rule on its own, and the whole pipeline with a scored stand-in model."""
import unittest
from unittest import mock

from tests.stub import C, fake_model, fake_model_scored
from tibetan_spellcheck.config import Settings
from tibetan_spellcheck.guards import PRESETS, GuardSettings, apply_guards, find_edits, piece_spans

SENT = "སྐད་ཡིག།ཁང་ཀྱི་ནང་ན།"            # piece 1 has the ཡིག fix, piece 2 the ཀྱི change
SENT_FIXED = "སྐད་ཡིགས།ཁང་གྱི་ནང་ན།"


class TestRules(unittest.TestCase):
    def test_no_rules_keeps_everything(self):
        out, edits = apply_guards(SENT, SENT_FIXED, [-0.001, -0.001])
        self.assertEqual(out, SENT_FIXED)
        self.assertTrue(all(e.accepted for e in edits))

    def test_low_confidence_piece_is_put_back_and_the_confident_one_kept(self):
        out, edits = apply_guards(SENT, SENT_FIXED, [-0.001, -0.05], GuardSettings(min_score=-0.01))
        self.assertEqual(out, "སྐད་ཡིགས།ཁང་ཀྱི་ནང་ན།")
        rejected = [e for e in edits if not e.accepted]
        self.assertEqual([(e.original, e.reason) for e in rejected], [("ཀྱི་", "low_confidence")])

    def test_edge_only_edit_is_rejected(self):
        out, edits = apply_guards("ཀ་ཁ", "ཀ་ཁ་", [-0.001], GuardSettings(skip_edge_only=True))
        self.assertEqual(out, "ཀ་ཁ")
        self.assertEqual(edits[0].reason, "edge_only")

    def test_protected_span_blocks_an_edit_inside_it(self):
        text = "ཨོཾ་ཀྱི་ཧཱུྃ།"
        pos = text.index("ཀྱི")
        out, edits = apply_guards(text, text.replace("ཀྱི", "གྱི"), [-0.001],
                                  GuardSettings(protect=True), protected=[(0, len(text))])
        self.assertEqual(out, text)
        self.assertEqual(edits[0].reason, "protected")
        self.assertLessEqual(edits[0].start, pos)

    def test_a_rewrite_is_rejected_whole(self):
        orig, new = "ཀ་ཁ་ག་ང་ཅ།", "ཀ་ཁ་ཆ་ཇ་ཉ།"
        out, edits = apply_guards(orig, new, [-0.001], GuardSettings(max_change_ratio=0.3))
        self.assertEqual(out, orig)
        self.assertTrue(all(e.reason == "rewrite" for e in edits))

    def test_explicit_pieces_decide_the_score_not_the_shads(self):
        # one shad-free line the pipeline cut into two model pieces; only the second is unsure
        orig, new = "ཀ་ཁ་ག་ང་", "ཀ་ཁ་ཅ་ང་"
        pieces = [(0, 4, -0.001), (4, 8, -0.09)]
        out, _ = apply_guards(orig, new, settings=GuardSettings(min_score=-0.01), pieces=pieces)
        self.assertEqual(out, orig)
        pieces = [(0, 4, -0.09), (4, 8, -0.001)]
        out, _ = apply_guards(orig, new, settings=GuardSettings(min_score=-0.01), pieces=pieces)
        self.assertEqual(out, new)

    def test_a_confident_fix_next_to_an_unsure_one_is_not_dragged_down(self):
        # a shad followed directly by the next syllable ("ཡིག།ཁང་") must not fuse the two changes
        # into one edit, or the unsure second piece would veto the confident first one
        orig, new = "སྐད་ཡིག།ཁང་ཀྱི་ནང་ན།", "སྐད་ཡིགས།ཁང་གྱི་ནང་ན།"
        out, edits = apply_guards(orig, new, [-0.001, -0.09], GuardSettings(min_score=-0.01))
        self.assertEqual(out, "སྐད་ཡིགས།ཁང་ཀྱི་ནང་ན།")
        self.assertEqual(len(edits), 2)

    def test_unchanged_text_has_no_edits(self):
        self.assertEqual(find_edits(SENT, SENT), [])

    def test_blank_pieces_take_no_score(self):
        spans = piece_spans("ཀ། ཁ།", [-0.1, -0.2])
        self.assertEqual([s[2] for s in spans], [-0.1, -0.2])

    def test_presets_are_ordered_strict_over_balanced(self):
        self.assertIsNone(PRESETS["off"])
        self.assertLess(PRESETS["strict"].min_score, 0)
        self.assertGreater(PRESETS["strict"].min_score, PRESETS["balanced"].min_score)


class TestPipelineWithGuards(unittest.TestCase):
    def test_guards_must_be_a_known_name(self):
        for bad in ("loose", "", None, 1):
            with self.assertRaises(ValueError):
                Settings(guards=bad)

    @mock.patch.object(C, "generate_batch", fake_model)
    def test_off_does_not_need_scores(self):
        # the unscored path is untouched: the scored function is never called
        with mock.patch.object(C, "generate_batch_scored", side_effect=AssertionError):
            self.assertEqual(C.correct([SENT])[0], SENT_FIXED)

    @mock.patch.object(C, "generate_batch_scored", fake_model_scored)
    def test_balanced_puts_back_the_unsure_edit_and_reports_it(self):
        d = C.correct_detailed([SENT], guards="balanced")[0]
        # strict/balanced cut-offs are -0.0095 / -0.0167: the -0.05 piece is rejected
        self.assertEqual(d["corrected"], "སྐད་ཡིགས།ཁང་ཀྱི་ནང་ན།")
        self.assertEqual(d["guards"]["preset"], "balanced")
        reasons = [r["reason"] for r in d["guards"]["rejected"]]
        self.assertTrue(reasons and set(reasons) == {"low_confidence"})
        self.assertEqual(d["guards"]["rejected"][0]["original"], "ཀྱི་")
        self.assertEqual(d["guards"]["rejected"][0]["model_wanted"], "གྱི་")

    @mock.patch.object(C, "generate_batch_scored", fake_model_scored)
    def test_a_confident_edit_survives_both_presets(self):
        for name in ("balanced", "strict"):
            out = C.correct(["སྐད་ཡིག།"], guards=name)[0]
            self.assertEqual(out, "སྐད་ཡིགས།")

    @mock.patch.object(C, "generate_batch_scored", fake_model_scored)
    def test_guards_run_before_normalize_and_particle_step(self):
        # the guard puts back the original ཀྱི; the particle step then sees it and, since the
        # syllable before ends in ང, fixes it to གི on its own rule
        out = C.correct([SENT], guards="balanced", fix_particles=True)[0]
        self.assertEqual(out, "སྐད་ཡིགས།ཁང་གི་ནང་ན།")

    @mock.patch.object(C, "generate_batch_scored", fake_model_scored)
    def test_mantra_line_is_left_alone_when_unsure(self):
        line = "ཨོཾ་ཀྱི་ཧཱུྃ།"
        self.assertEqual(C.correct([line], guards="balanced")[0], line)

    @mock.patch.object(C, "generate_batch_scored", fake_model_scored)
    def test_failed_line_still_comes_back_unchanged(self):
        def boom(chunks, device, settings=None):
            raise RuntimeError("x")
        with mock.patch.object(C, "generate_batch_scored", boom):
            res, failed = C.correct_lines(["ཀ་ཁ།"], guards="balanced")
        self.assertEqual((res, failed), (["ཀ་ཁ།"], [0]))


if __name__ == "__main__":
    unittest.main()
