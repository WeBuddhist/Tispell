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


def fake_model_scored(chunks, device, settings=None):
    """Like fake_model, plus a confidence per chunk: sure (-0.001) about the ཡིག fix, unsure (-0.05)
    about a chunk where the stand-in changes a particle."""
    texts = fake_model(chunks, device, settings)
    return texts, [-0.05 if "ཀྱི" in c else -0.001 for c in chunks]
