"""Model pre-compute: fill each segment's model suggestion at upload time.

TICKET 03. The weak model runs ONCE, when a document is uploaded, as a
background task — never per-segment during review. Each segment's
``tispell_output`` (the suggestion), ``confidence`` and ``model_version`` are
filled by running the :class:`~tispell.corrector.Corrector` seam over its
``original_text``. Review then reads those pre-computed fields straight from
the database, so it is instant and the remote model is never called live.

Lifecycle (``documents.status``)::

    new  --(background)-->  processing  -->  ready
                                   \\-->  failed   (corrector errored)

Re-scoring is safe to run again: it only (re)fills segments that have NO review
yet. A segment that any annotator has already reviewed is left untouched, so
human labels are never clobbered by a later model run.

The scoring helpers take an open :class:`~sqlalchemy.orm.Session` and do NOT
commit — the caller owns the transaction. :func:`run_precompute` is the
background entry point: it owns its own short transactions because the HTTP
request's session is already closed by the time it runs.
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .corrector import Corrector
from .db.engine import session_scope
from .db.models import Document, Review, Segment

log = logging.getLogger("tispell.precompute")

# Document statuses this module drives (subset of models.DOCUMENT_STATUSES).
STATUS_PROCESSING = "processing"
STATUS_READY = "ready"
STATUS_FAILED = "failed"


def _segment_has_review(session: Session, segment_id: int) -> bool:
    """True if any annotator has already reviewed this segment.

    Reviews are append-only (many per segment), so the mere existence of one
    row means the segment carries human judgement and must not be overwritten.
    """
    return session.execute(
        select(Review.id).where(Review.segment_id == segment_id).limit(1)
    ).first() is not None


def score_document(session: Session, document: Document,
                   corrector: Corrector) -> int:
    """Fill model fields for every not-yet-reviewed segment of ``document``.

    Runs the corrector over each segment's ``original_text`` and stores the
    suggestion, confidence and model version. Segments that already have a
    review are skipped (their human-touched fields are preserved). Returns the
    number of segments scored. Caller owns the transaction (no commit here).
    """
    model_version = getattr(corrector, "model_version", None)
    segments = session.execute(
        select(Segment)
        .where(Segment.document_id == document.id)
        .order_by(Segment.index)
    ).scalars().all()

    scored = 0
    for segment in segments:
        if _segment_has_review(session, segment.id):
            continue
        result = corrector.correct(segment.original_text)
        segment.tispell_output = result["corrected_text"]
        segment.confidence = result["confidence"]
        segment.model_version = model_version
        scored += 1
    return scored


def run_precompute(session_factory: sessionmaker, corrector: Corrector,
                   document_id: int) -> None:
    """Background entry point: score a document end-to-end and mark it ready.

    Opens its own transactions. Moves the document ``new -> processing -> ready``
    (or ``-> failed`` if the corrector raises). Unknown ``document_id`` is a
    no-op. Safe to call again to re-score (only unreviewed segments are filled).
    """
    with session_scope(session_factory) as session:
        document = session.get(Document, document_id)
        if document is None:
            log.warning("precompute: document %s not found", document_id)
            return
        document.status = STATUS_PROCESSING

    try:
        with session_scope(session_factory) as session:
            document = session.get(Document, document_id)
            if document is None:  # pragma: no cover - deleted mid-flight
                return
            count = score_document(session, document, corrector)
            document.status = STATUS_READY
        log.info("precompute: document %s scored %d segment(s) -> ready",
                 document_id, count)
    except Exception:  # noqa: BLE001 - background task must not crash silently
        log.exception("precompute: scoring document %s failed", document_id)
        with session_scope(session_factory) as session:
            document = session.get(Document, document_id)
            if document is not None:
                document.status = STATUS_FAILED


def scored_segment_count(session: Session, document_id: int) -> int:
    """How many of a document's segments carry a model suggestion."""
    return int(session.execute(
        select(func.count(Segment.id))
        .where(Segment.document_id == document_id)
        .where(Segment.model_version.is_not(None))
    ).scalar_one())
