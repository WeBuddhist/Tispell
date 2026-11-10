"""A stand-in for the ByT5 model so the pipeline tests run without weights or a GPU."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "packages" / "tibetan-particles" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

C = importlib.import_module("tibetan_spellcheck.correct")   # the module, not the correct() function


def fake_model(chunks, device, settings=None):
    """Deterministic 'corrections': ཡིག -> ཡིགས, ཀྱི -> གྱི (a wrong particle on purpose, so step 4 has work)."""
    return [c.replace("ཡིག", "ཡིགས").replace("ཀྱི", "གྱི") for c in chunks]
