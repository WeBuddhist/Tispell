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
import os
from typing import Protocol, TypedDict, runtime_checkable


class Correction(TypedDict):
    corrected_text: str
    confidence: float


@runtime_checkable
class Corrector(Protocol):
    """Narrow seam: text in, corrected text + a [0, 1] confidence out.

    Implementations also carry a ``model_version`` string — the provenance
    stamp recorded on every segment/review the corrector produces.
    """

    model_version: str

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


# Env that points the app at the remote (Modal-hosted) model.
MODAL_URL_ENV = "TISPELL_MODAL_URL"
MODAL_TOKEN_ENV = "TISPELL_MODAL_TOKEN"
MODAL_MODEL_VERSION_ENV = "TISPELL_MODEL_VERSION"
DEFAULT_MODAL_MODEL_VERSION = "tibetan-byt5-v12b"


class ModalCorrector:
    """A thin HTTP client for the real model hosted on Modal (inference-only).

    This is deliberately a stub: it POSTs ``{"text": ...}`` to ``base_url`` and
    reads back ``{"corrected_text": ..., "confidence": ...}``. It is NEVER used
    in tests — the seam exists so :func:`default_corrector` can swap it in from
    env in prod without touching any caller. ``httpx`` is imported lazily so the
    module has no hard network dependency when only the fake is used.
    """

    def __init__(self, base_url: str, token: str = "",
                 model_version: str = DEFAULT_MODAL_MODEL_VERSION,
                 timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.model_version = model_version
        self.timeout = timeout

    def correct(self, text: str) -> Correction:
        import httpx

        headers = {"Authorization": "Bearer %s" % self.token} if self.token else {}
        resp = httpx.post(self.base_url, json={"text": text},
                          headers=headers, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        return {
            "corrected_text": payload["corrected_text"],
            "confidence": float(payload["confidence"]),
        }


def default_corrector() -> Corrector:
    """The corrector the app uses when none is injected.

    When ``TISPELL_MODAL_URL`` is set the Modal-backed client is used; otherwise
    the deterministic fake, so tests and a model-less local run need no network.
    """
    base_url = os.environ.get(MODAL_URL_ENV)
    if base_url:
        return ModalCorrector(
            base_url=base_url,
            token=os.environ.get(MODAL_TOKEN_ENV, ""),
            model_version=os.environ.get(
                MODAL_MODEL_VERSION_ENV, DEFAULT_MODAL_MODEL_VERSION),
        )
    return FakeCorrector()
