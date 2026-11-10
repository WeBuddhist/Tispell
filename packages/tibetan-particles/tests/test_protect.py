"""Protected spans (mantra clauses, bracket quotes) and fix_with_report."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from tibetan_particles import fix_genitive_particles, fix_with_report, protected_spans  # noqa: E402
from tibetan_particles.segment import active_backend  # noqa: E402

PROSE = "བོད་གྱི་སྐད་ཡིག།"                      # wrong particle: ད takes ཀྱི
PROSE_FIXED = "བོད་ཀྱི་སྐད་ཡིག།"
MANTRA = "ཨོཾ་ཨཱཿཧཱུྃ་བཛྲ་གུ་རུ་པདྨ་སིདྡྷི་ཧཱུྃ།"
MANTRA_WITH_BAD_PARTICLE = "ཨོཾ་ཧཱུྃ་བོད་གྱི་པདྨ་ཧཱུྃ།"   # a mantra clause that contains a wrong-looking particle


def modes():
    return (False, True) if active_backend() else (False,)


class TestProtectedSpans(unittest.TestCase):
    def test_plain_prose_has_no_protected_span(self):
        for text in (PROSE, "ཁང་པའི་སྒོ་ཁ་ཕྱེ།", "ཁྱིམ་ཀྱིས་ལས་ཀ་བྱས།", ""):
            with self.subTest(text=text):
                self.assertEqual(protected_spans(text), [])

    def test_mantra_clause_is_protected_whole(self):
        spans = protected_spans(MANTRA)
        self.assertEqual([(s.start, s.end, s.kind) for s in spans], [(0, len(MANTRA) - 1, "mantra")])

    def test_om_opening_protects_the_clause(self):
        spans = protected_spans("ཨོཾ་མ་ཎི་པདྨེ་ཧཱུྃ།")
        self.assertEqual([s.kind for s in spans], ["mantra"])

    def test_one_sanskrit_mark_in_prose_is_not_enough(self):
        text = "ཧཱུྃ་གི་སྐད་ཡིག།"
        self.assertEqual(protected_spans(text), [])

    def test_bracket_quotes(self):
        text = "ཁོང་གིས་“བོད་གྱི་སྐད”ཅེས་སྨྲས།"
        spans = protected_spans(text)
        self.assertEqual([s.kind for s in spans], ["quote"])
        s = spans[0]
        self.assertEqual(text[s.start:s.end], "“བོད་གྱི་སྐད”")

    def test_spans_sorted_and_merged(self):
        text = "“ཨོཾ་ཧཱུྃ་ཧཱུྃ་པདྨ།”"
        spans = protected_spans(text)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].kind, "mantra+quote")


class TestFixWithReport(unittest.TestCase):
    def test_unprotected_equals_fix_genitive_particles(self):
        for use_botok in modes():
            for text in (PROSE, PROSE_FIXED, MANTRA, MANTRA_WITH_BAD_PARTICLE, "ཁྱིམ་ཀྱིས་ལས་ཀ་བྱས།", ""):
                with self.subTest(use_botok=use_botok, text=text):
                    self.assertEqual(fix_with_report(text, use_botok).text,
                                     fix_genitive_particles(text, use_botok))

    def test_report_lists_the_applied_edit_with_offsets(self):
        for use_botok in modes():
            r = fix_with_report(PROSE, use_botok)
            self.assertEqual(r.text, PROSE_FIXED)
            self.assertEqual(len(r.applied), 1)
            e = r.applied[0]
            self.assertEqual((PROSE[e.start:e.end], e.expected), ("གྱི", "ཀྱི"))
            self.assertEqual(r.skipped, [])

    def test_protected_span_skips_the_edit_and_reports_it(self):
        for use_botok in modes():
            with self.subTest(use_botok=use_botok):
                unprotected = fix_with_report(MANTRA_WITH_BAD_PARTICLE, use_botok, protect=False)
                protected = fix_with_report(MANTRA_WITH_BAD_PARTICLE, use_botok, protect=True)
                if not unprotected.applied:
                    self.skipTest("this tokenizer makes no edit here, nothing to protect")
                self.assertEqual(protected.text, MANTRA_WITH_BAD_PARTICLE)
                self.assertEqual(protected.applied, [])
                self.assertEqual(len(protected.skipped), len(unprotected.applied))

    def test_text_outside_the_protected_span_is_still_fixed(self):
        text = MANTRA_WITH_BAD_PARTICLE + PROSE
        for use_botok in modes():
            with self.subTest(use_botok=use_botok):
                out = fix_with_report(text, use_botok, protect=True).text
                self.assertEqual(out, MANTRA_WITH_BAD_PARTICLE + PROSE_FIXED)

    def test_quote_keeps_its_wrong_particle_but_prose_outside_is_fixed(self):
        text = "“བོད་གྱི་སྐད” དང་བོད་གྱི་ཡུལ།"
        for use_botok in modes():
            with self.subTest(use_botok=use_botok):
                out = fix_with_report(text, use_botok, protect=True).text
                self.assertEqual(out, "“བོད་གྱི་སྐད” དང་བོད་ཀྱི་ཡུལ།")

    def test_protection_never_adds_edits(self):
        for use_botok in modes():
            for text in (PROSE, MANTRA, MANTRA_WITH_BAD_PARTICLE + PROSE):
                a = fix_with_report(text, use_botok, protect=False)
                b = fix_with_report(text, use_botok, protect=True)
                self.assertLessEqual(len(b.applied), len(a.applied))


if __name__ == "__main__":
    unittest.main()
