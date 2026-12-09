"""The corrector seam: the fake is deterministic and is what the app holds."""
from __future__ import annotations

from tispell.corrector import Corrector, FakeCorrector, default_corrector


def test_fake_is_deterministic():
    a = FakeCorrector().correct(" བཀྲ་ཤིས་  བདེ་ལེགས། ")
    b = FakeCorrector().correct(" བཀྲ་ཤིས་  བདེ་ལེགས། ")
    assert a == b
    assert set(a) == {"corrected_text", "confidence"}
    assert 0.0 <= a["confidence"] <= 1.0


def test_fake_collapses_whitespace():
    out = FakeCorrector().correct("  hello   world  ")
    assert out["corrected_text"] == "hello world"


def test_fake_satisfies_protocol():
    assert isinstance(FakeCorrector(), Corrector)


def test_app_holds_injected_corrector(app, corrector):
    assert app.state.corrector is corrector


def test_default_corrector_is_fake():
    assert isinstance(default_corrector(), FakeCorrector)
