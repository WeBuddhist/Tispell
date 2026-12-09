"""HTTP-seam tests for ticket 04: pool & claim lifecycle, via TestClient.

Each test uses the disposable in-memory DB from conftest. Different annotators
are simulated purely through the current-user seam: the ``X-Dev-User-Email``
header selects who the acting reviewer is on each request. Elapsed time (for
auto-release) is simulated by back-dating a claim's ``last_active_at`` directly
in the DB, so the sweep is deterministic and the suite needs no real waiting.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

import pytest

from tispell.auth import DEV_USER_HEADER
from tispell.claims import stale_claim_minutes
from tispell.db.models import Claim, Review, Segment, User

ADMIN = {DEV_USER_HEADER: "admin@example.com"}
ALICE = {DEV_USER_HEADER: "alice@example.com"}
BOB = {DEV_USER_HEADER: "bob@example.com"}


@pytest.fixture(autouse=True)
def _admin_allowlist(monkeypatch):
    # alice/bob stay plain annotators; only admin may upload.
    monkeypatch.setenv("TISPELL_ADMIN_EMAILS", "admin@example.com")


def _upload(client, text="ཀ།ཁ།ག།", title="A document"):
    resp = client.post(
        "/api/documents",
        files={"file": ("doc.txt", text.encode("utf-8"))},
        data={"title": title},
        headers=ADMIN,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _pool_entry(client, doc_id, headers):
    body = client.get("/api/pool", headers=headers).json()
    return next(d for d in body["documents"] if d["id"] == doc_id)


# --------------------------------------------------------------------------
# Pool visibility
# --------------------------------------------------------------------------
def test_pool_lists_documents_with_progress(client):
    doc_id = _upload(client, text="ཀ།ཁ།ག།")  # 3 segments
    entry = _pool_entry(client, doc_id, ALICE)
    assert entry["total_segments"] == 3
    assert entry["reviewed_segments"] == 0
    assert entry["available"] is True
    assert entry["claimed"] is False
    assert entry["claimed_by_me"] is False
    assert entry["claimed_by"] is None


def test_pool_reports_reviewed_progress(client, session_factory):
    doc_id = _upload(client, text="ཀ།ཁ།ག།")
    # Make sure alice exists as a user, then review one segment directly
    # (there is no review endpoint until a later ticket).
    client.get("/api/me", headers=ALICE)
    with session_factory() as s:
        alice_id = s.execute(
            select(User).where(User.email == "alice@example.com")).scalar_one().id
        seg = s.execute(
            select(Segment).where(Segment.document_id == doc_id)
            .order_by(Segment.index)).scalars().first()
        s.add(Review(segment_id=seg.id, reviewer_id=alice_id,
                     final_text=seg.original_text, action="accept"))
        s.commit()
    entry = _pool_entry(client, doc_id, ALICE)
    assert entry["total_segments"] == 3
    assert entry["reviewed_segments"] == 1


# --------------------------------------------------------------------------
# Claim / double-claim
# --------------------------------------------------------------------------
def test_claim_marks_document_held_by_me(client):
    doc_id = _upload(client)
    resp = client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)
    assert resp.status_code == 200, resp.text
    assert resp.json()["claimed_by_me"] is True

    mine = _pool_entry(client, doc_id, ALICE)
    assert mine["claimed"] is True
    assert mine["claimed_by_me"] is True
    assert mine["available"] is False
    assert mine["claimed_by"] == "alice@example.com"


def test_second_annotator_cannot_claim_held_document(client):
    doc_id = _upload(client)
    assert client.post("/api/documents/%d/claim" % doc_id, headers=ALICE).status_code == 200

    blocked = client.post("/api/documents/%d/claim" % doc_id, headers=BOB)
    assert blocked.status_code == 409
    assert "alice@example.com" in blocked.json()["detail"]

    # Bob sees it as claimed-by-someone-else, not his.
    bobs_view = _pool_entry(client, doc_id, BOB)
    assert bobs_view["claimed"] is True
    assert bobs_view["claimed_by_me"] is False
    assert bobs_view["claimed_by"] == "alice@example.com"


def test_reclaim_by_holder_is_idempotent(client):
    doc_id = _upload(client)
    first = client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)
    again = client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)
    assert first.status_code == 200
    assert again.status_code == 200
    assert again.json()["claimed_by_me"] is True


def test_claim_missing_document_is_404(client):
    assert client.post("/api/documents/999/claim", headers=ALICE).status_code == 404


# --------------------------------------------------------------------------
# Release
# --------------------------------------------------------------------------
def test_holder_can_release_and_document_returns_to_pool(client):
    doc_id = _upload(client)
    client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)

    released = client.post("/api/documents/%d/release" % doc_id, headers=ALICE)
    assert released.status_code == 200
    assert released.json()["released"] is True

    back = _pool_entry(client, doc_id, ALICE)
    assert back["available"] is True
    assert back["claimed"] is False

    # And now Bob can take it.
    assert client.post("/api/documents/%d/claim" % doc_id, headers=BOB).status_code == 200


def test_non_holder_cannot_release(client):
    doc_id = _upload(client)
    client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)

    resp = client.post("/api/documents/%d/release" % doc_id, headers=BOB)
    assert resp.status_code == 403
    # Alice still holds it.
    assert _pool_entry(client, doc_id, ALICE)["claimed_by_me"] is True


def test_release_unclaimed_document_is_404(client):
    doc_id = _upload(client)
    resp = client.post("/api/documents/%d/release" % doc_id, headers=ALICE)
    assert resp.status_code == 404


def test_release_missing_document_is_404(client):
    assert client.post("/api/documents/999/release", headers=ALICE).status_code == 404


# --------------------------------------------------------------------------
# Auto-release after inactivity
# --------------------------------------------------------------------------
def _backdate_claim(session_factory, doc_id, minutes):
    """Push a claim's last activity ``minutes`` into the past."""
    with session_factory() as s:
        claim = s.execute(
            select(Claim).where(Claim.document_id == doc_id)).scalar_one()
        claim.last_active_at = datetime.utcnow() - timedelta(minutes=minutes)
        s.commit()


def test_stale_claim_is_auto_released_and_reclaimable(client, session_factory):
    doc_id = _upload(client)
    client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)

    # Simulate Alice going idle past the 30-minute window.
    _backdate_claim(session_factory, doc_id, stale_claim_minutes() + 1)

    # Bob can now claim it: the stale sweep frees it on the way in.
    taken = client.post("/api/documents/%d/claim" % doc_id, headers=BOB)
    assert taken.status_code == 200
    assert taken.json()["claimed_by_me"] is True

    held = _pool_entry(client, doc_id, BOB)
    assert held["claimed_by"] == "bob@example.com"
    # Exactly one live claim row survives (Alice's was swept, not duplicated).
    with session_factory() as s:
        rows = s.execute(
            select(Claim).where(Claim.document_id == doc_id)).scalars().all()
        assert len(rows) == 1


def test_reading_pool_auto_releases_stale_claim(client, session_factory):
    doc_id = _upload(client)
    client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)
    _backdate_claim(session_factory, doc_id, stale_claim_minutes() + 1)

    # Merely reading the pool sweeps the stale claim.
    entry = _pool_entry(client, doc_id, BOB)
    assert entry["available"] is True
    assert entry["claimed"] is False


def test_claim_active_within_window_is_not_released(client, session_factory):
    doc_id = _upload(client)
    client.post("/api/documents/%d/claim" % doc_id, headers=ALICE)
    # Idle, but still inside the window.
    _backdate_claim(session_factory, doc_id, stale_claim_minutes() - 1)

    blocked = client.post("/api/documents/%d/claim" % doc_id, headers=BOB)
    assert blocked.status_code == 409
    assert _pool_entry(client, doc_id, ALICE)["claimed_by_me"] is True
