"""botok-rs backend tests. Skipped when botok_rs is not installed."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tibetan_particles import segment  # noqa: E402
from tibetan_particles.segment import (  # noqa: E402
    HAS_BOTOK_RS,
    Tok,
    _byte_to_char_table,
    reset_tokenizer_cache,
    tokenize,
)


@unittest.skipUnless(HAS_BOTOK_RS, "botok_rs not installed")
class TestBotokRsOffsets(unittest.TestCase):
    def setUp(self):
        reset_tokenizer_cache()
        self._prev = os.environ.get("TIBETAN_PARTICLES_TOKENIZER")
        os.environ["TIBETAN_PARTICLES_TOKENIZER"] = "rs"

    def tearDown(self):
        reset_tokenizer_cache()
        if self._prev is None:
            os.environ.pop("TIBETAN_PARTICLES_TOKENIZER", None)
        else:
            os.environ["TIBETAN_PARTICLES_TOKENIZER"] = self._prev

    def test_byte_to_char_table_on_tibetan(self):
        # Each Tibetan letter is 3 UTF-8 bytes; tsek/shad too.
        text = "བཀྲ་ཤིས།"
        table = _byte_to_char_table(text)
        encoded = text.encode("utf-8")
        self.assertEqual(len(table), len(encoded) + 1)
        self.assertEqual(table[0], 0)
        self.assertEqual(table[len(encoded)], len(text))
        # Round-trip: every character start byte maps to its index.
        byte_i = 0
        for char_i, ch in enumerate(text):
            self.assertEqual(table[byte_i], char_i)
            byte_i += len(ch.encode("utf-8"))

    def test_tokenize_offsets_are_character_indices(self):
        text = "ཡིག་གྱི་ནང་ན།"
        toks = tokenize(text)
        self.assertIsNotNone(toks)
        self.assertGreater(len(toks), 0)
        for t in toks:
            self.assertIsInstance(t, Tok)
            self.assertEqual(text[t.start:t.end], t.text)
            # Character offsets must be within the Python string, not raw UTF-8 length.
            self.assertLessEqual(t.end, len(text))
            self.assertGreaterEqual(t.start, 0)

    def test_offset_mismatch_returns_none(self):
        # If converted slices disagree with token.text, tokenize must return None.
        text = "བོད་ཀྱི་སྐད།"

        class FakeTok:
            def __init__(self, text, start, length, pos="PART", chunk_type="TEXT", syls=None):
                self.text = text
                self.start = start
                self.len = length
                self.pos = pos
                self.chunk_type = chunk_type
                self.syls = syls or []

        class FakeWt:
            def tokenize(self, _text, split_affixes=False):
                # Deliberately wrong token text for the claimed byte span.
                return [FakeTok("WRONG", 0, len(text.encode("utf-8")))]

        with mock.patch.object(segment, "get_tokenizer", return_value=FakeWt()):
            with mock.patch.object(segment, "_resolve_backend", return_value="rs"):
                self.assertIsNone(tokenize(text))


if __name__ == "__main__":
    unittest.main(verbosity=2)
