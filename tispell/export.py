"""Recombine & export (ticket 06): the two outputs the platform produces.

* :func:`recombined_text` stitches a document back together from its segments'
  golden ``final_text`` (the caller's latest review per segment, falling back to
  the original for any segment not yet reviewed), in index order. Because the
  segments partition the source text exactly, this yields the fully corrected
  document.
* :func:`export_rows` yields the reviewed segments as portable records — one per
  segment — for a JSONL training-data export. It **includes kept-original
  (no-change) rows** and **excludes flagged** segments.

In the private model each user owns and reviews their own documents, so both are
scoped to the owner (``reviewer_id``) rather than a shared admin pool.
"""
from __future__ import annotations

from typing import Iterable, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db.models import Segment
from .reviews import latest_review_for


def recombined_text(session: Session, document_id: int, reviewer_id: int) -> str:
    """The document rebuilt from each segment's golden text, in index order.

    Uses the reviewer's latest review per segment; a segment with no review
    falls back to its original text, so a partially-reviewed document still
    recombines into complete text.
    """
    segments = session.execute(
        select(Segment).where(Segment.document_id == document_id)
        .order_by(Segment.index)).scalars().all()
    pieces: List[str] = []
    for seg in segments:
        review = latest_review_for(session, seg.id, reviewer_id)
        pieces.append(review.final_text if review is not None else seg.original_text)
    return "".join(pieces)


def export_rows(session: Session, document_ids: Iterable[int],
                reviewer_id: int) -> List[dict]:
    """Reviewed segments across ``document_ids`` as export records.

    One record per segment that has a review by ``reviewer_id``, ordered by
    document then index. Flagged segments are excluded; kept-original (action
    ``reject``) rows are kept — a no-change review is still training signal.
    """
    ids = list(document_ids)
    if not ids:
        return []
    segments = session.execute(
        select(Segment).where(Segment.document_id.in_(ids))
        .order_by(Segment.document_id, Segment.index)).scalars().all()
    rows: List[dict] = []
    for seg in segments:
        review = latest_review_for(session, seg.id, reviewer_id)
        if review is None or review.flagged:
            continue
        rows.append({
            "segment_id": seg.id,
            "document_id": seg.document_id,
            "original_text": seg.original_text,
            "final_text": review.final_text,
            "action": review.action,
            "was_human_edited": review.was_human_edited,
            "model_version": review.model_version,
        })
    return rows
