"""Hand-written safety sentences for the genitive/agentive post-processor.

Most of these are controls: the particle is already the one the preceding syllable's
final letter calls for, so the output must equal the input. Two (and two variants)
contain a real mismatch and must be fixed. The post-processor is called directly; it
needs neither the model nor an HF token.

Run the tests:   python -m unittest tests.test_traps -v
Print a report:  python tests/test_traps.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tibetan_particles.particles import fix_genitive_particles  # noqa: E402
from tibetan_particles.segment import active_backend  # noqa: E402

# (label, input, expected output). expected == input means "must pass untouched".
TRAPS = [
    ("1  whitelist ཤིན་ཏུ, agentive ཀྱིས after ས (correct)",
     "སློབ་མ་རྣམས་ཀྱིས་དཔེ་དེབ་དེ་ཤིན་ཏུ་ལེགས་པར་བཀླགས།", None),
    ("2  agentive གིས after ང (correct), compound དམིགས་བསྟན",
     "ཁོང་གིས་དམིགས་བསྟན་ལས་ཀ་བྱས།", None),
    ("3  auxiliary བྱེད་ཀྱི་ཡོད, ཀྱི after ད (correct)",
     "ཁོ་རང་ཚོས་དེ་རིང་ལས་ཀ་བྱེད་ཀྱི་ཡོད།", None),
    ("4  negation མ་ and ཡི་གེ, agentive གིས (correct)",
     "ཁོང་གིས་ཡི་གེ་དེ་མ་བྲིས་པར་སློབ་གྲྭར་སོང།", None),
    ("5  genitive ཀྱི after ད (correct)",
     "བོད་ཀྱི་རིག་གཞུང་དང་སྤྱི་ཚོགས་ནི་ཧ་ཅང་ཕྱུག་པོ་ཡོད།", None),
    ("6  agentive ཀྱིས after ས (correct)",
     "བཀྲ་ཤིས་ཀྱིས་དེབ་དེ་ཀློག་བཞིན་འདུག", None),
    ("7  agentive གྱིས after ར (correct)",
     "དཔའ་བོའི་དཔའ་ངར་གྱིས་དགྲ་བོ་ཕམ་པར་བྱས།", None),
    ("8  words that merely contain particle-like pieces",
     "ཆོས་རྒྱུད་འཛིན་མཁན་ཚོས་གཙུག་ལག་ཁང་དུ་མཆོད་འབུལ་བྱས།", None),
    ("9  MISMATCH: བོད་གྱི -> བོད་ཀྱི (ད takes ཀྱི)",
     "བོད་གྱི་སྐད་ཡིག་འདི་ཉམས་གསོ་བྱེད་དགོས།", "བོད་ཀྱི་སྐད་ཡིག་འདི་ཉམས་གསོ་བྱེད་དགོས།"),
    ("10 MISMATCH: ཁོང་གྱིས -> ཁོང་གིས (ང takes གིས)",
     "ཁོང་གྱིས་ཡི་གེ་དེ་བྲིས་སོང་།", "ཁོང་གིས་ཡི་གེ་དེ་བྲིས་སོང་།"),
    ("10b MISMATCH: ཁོང་ཀྱིས -> ཁོང་གིས",
     "ཁོང་ཀྱིས་ཡི་གེ་དེ་བྲིས་སོང་།", "ཁོང་གིས་ཡི་གེ་དེ་བྲིས་སོང་།"),
    ("10c as pasted: correct, stray space before the tsheg (pre_process_text removes it upstream)",
     "ཁོང་གིས ་ཡི་གེ་དེ་བྲིས་སོང་།", None),
]


def modes():
    return (False, True) if active_backend() else (False,)


class TestTraps(unittest.TestCase):
    def test_traps(self):
        for use_botok in modes():
            for label, text, expected in TRAPS:
                with self.subTest(use_botok=use_botok, case=label):
                    self.assertEqual(fix_genitive_particles(text, use_botok), text if expected is None else expected)


if __name__ == "__main__":
    for use_botok in modes():
        print(f"\n=== {'Botok' if use_botok else 'regex fallback'} ===")
        bad = 0
        for label, text, expected in TRAPS:
            out = fix_genitive_particles(text, use_botok)
            want = text if expected is None else expected
            status = ("untouched" if out == text else "EDITED") + ("  ok" if out == want else "  <-- UNEXPECTED")
            bad += out != want
            print(f"[{label}]\n   in : {text}\n   out: {out}\n   -> {status}")
        print(f"\n{len(TRAPS) - bad}/{len(TRAPS)} as expected")
