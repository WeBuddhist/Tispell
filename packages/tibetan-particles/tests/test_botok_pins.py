"""Regression pins on Python botok's PART tags.

The particle rule only touches a token that botok tags PART. These sentences and tags
were recorded from botok 1.1.6. They are a tripwire, not a statement about correct
Tibetan: if a botok upgrade changes a tag, this fails and the edits need re-auditing
(scripts/audit_genitive_edits.py in tibetan-spellcheck) before the new version is trusted.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tibetan_particles import segment  # noqa: E402

PINS = [
    ("ཡིག་གྱི་ནང་ན།", [("གྱི་", "PART")]),
    ("ཁང་ཀྱི་ནང་ན།", [("ཀྱི་", "PART")]),
    ("ཆོས་ཀྱི་སྒོ་ཡིན།", [("ཀྱི་", "PART")]),
    ("ཁྱིམ་གྱིས་ལས་ཀ་བྱས།", [("གྱིས་", "PART")]),
    ("བོད་ཀྱི་རིག་གཞུང་དང་སྤྱི་ཚོགས་ནི་ཧ་ཅང་ཕྱུག་པོ་ཡོད།", [("ཀྱི་", "PART")]),
    ("ཁོང་གིས་ཡི་གེ་དེ་མ་བྲིས་པར་སློབ་གྲྭར་སོང།", [("གིས་", "PART"), ("མ་", "PART")]),
    ("ཤིན་ཏུ་ཡག་པོ་དང་ཀུན་ཏུ་བཟང་པོ།", [("ཏུ་", "PART")]),
    ("ཅི་ནས་ཀྱང་གྱིས་ཞེས་བྱ།", [("ནས་", "PART"), ("ཀྱང་", "PART"), ("གྱིས་", "PART"), ("ཞེས་", "PART")]),
]


@unittest.skipUnless(segment.HAS_BOTOK_PY, "python botok not installed")
class TestBotokPins(unittest.TestCase):
    def setUp(self):
        self._prev = os.environ.get("TIBETAN_PARTICLES_TOKENIZER")
        os.environ["TIBETAN_PARTICLES_TOKENIZER"] = "py"
        segment.reset_tokenizer_cache()

    def tearDown(self):
        if self._prev is None:
            os.environ.pop("TIBETAN_PARTICLES_TOKENIZER", None)
        else:
            os.environ["TIBETAN_PARTICLES_TOKENIZER"] = self._prev
        segment.reset_tokenizer_cache()

    def test_part_tags_are_unchanged(self):
        for text, want in PINS:
            with self.subTest(text=text):
                toks = segment.tokenize(text)
                self.assertIsNotNone(toks)
                self.assertEqual([(t.text, t.pos) for t in toks if t.pos == "PART"], want)

    def test_offsets_slice_back_to_the_token_text(self):
        for text, _ in PINS:
            for t in segment.tokenize(text):
                self.assertEqual(text[t.start:t.end], t.text)


if __name__ == "__main__":
    unittest.main()
