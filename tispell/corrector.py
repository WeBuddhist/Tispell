"""The corrector seam.

The weak spell-correction model is NOT loaded in-process. Everything that needs
a correction goes through the narrow :class:`Corrector` interface::

    correct(text: str) -> {"corrected_text": str, "confidence": float}

A later ticket provides the real implementation (a remote Modal call). In this
ticket, and in tests, the only implementation is :class:`FakeCorrector`, which
is fully deterministic and needs no GPU or network.

The app holds a single corrector instance (see :func:`tispell.app.create_app`),
so tests inject the fake simply by constructing the app with it.
"""
from __future__ import annotations

import hashlib
from typing import Protocol, TypedDict, runtime_checkable


class Correction(TypedDict):
    corrected_text: str
    confidence: float


@runtime_checkable
class Corrector(Protocol):
    """Narrow seam: text in, corrected text + a [0, 1] confidence out."""

    def correct(self, text: str) -> Correction:  # pragma: no cover - protocol
        ...


# The model identifier a corrector stamps onto segments/reviews for provenance.
FAKE_MODEL_VERSION = "fake-0"


class FakeCorrector:
    """A deterministic stand-in for the real model.

    * ``corrected_text`` is the input stripped of leading/trailing whitespace
      with internal runs of spaces collapsed — a cheap, stable transform that is
      occasionally a no-op and occasionally a real edit, which is enough to
      exercise the review flow in tests without any model.
    * ``confidence`` is derived from a hash of the input, so it is stable across
      runs and processes but varies per input across the whole [0, 1] range.
    """

    model_version = FAKE_MODEL_VERSION

    def correct(self, text: str) -> Correction:
        corrected = " ".join(text.split())
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        # Map the first two bytes to a stable value in [0, 1].
        confidence = ((digest[0] << 8) | digest[1]) / 65535.0
        return {"corrected_text": corrected, "confidence": round(confidence, 6)}


def default_corrector() -> Corrector:
    """The corrector the app uses when none is injected.

    In this ticket there is no real model wired in, so the default is the
    deterministic fake. A later ticket swaps in the Modal-backed corrector here
    (guarded by env), without changing any caller.
    """
    return FakeCorrector()
