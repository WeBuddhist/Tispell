"""HTTP-seam tests for ticket 06: recombine & export.

Uses the disposable in-memory DB from conftest. The fake corrector collapses
internal whitespace, so a double-spaced segment gets a suggestion that differs
from its original — enough to prove recombination reflects the golden answers.
"""
from __future__ import annotations

import json

from tispell.auth import DEV_USER_HEADER

ALICE = {DEV_USER_HEADER: "alice@example.com"}
BOB = {DEV_USER_HEADER: "bob@example.com"}

TEXT = "ཀ  ཁ།ག  ང་།ཅ  ཆ།"  # 3 double-spaced segments


def _setup(client, headers=ALICE, text=TEXT):
    up = client.post(
        "/api/documents",
        files={"file": ("doc.txt", text.encode("utf-8"))},
        data={"title": "A document"},
        headers=headers,
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    segs = client.get(
        "/api/documents/%d/segments" % doc_id, headers=headers).json()["segments"]
    return doc_id, segs


def _review(client, segment_id, body, headers=ALICE):
    return client.post(
        "/api/segments/%d/review" % segment_id, json=body, headers=headers)


def _jsonl(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# --------------------------------------------------------------------------
# Recombine
# --------------------------------------------------------------------------
def test_recombined_matches_final_answers_in_order(client):
    doc_id, segs = _setup(client)
    finals = []
    for s in segs:
        finals.append(_review(client, s["id"], {"action": "accept"}).json()["final_text"])
    body = client.get("/api/documents/%d/recombined" % doc_id, headers=ALICE).json()
    assert body["text"] == "".join(finals)


def test_recombined_falls_back_to_original_for_unreviewed(client):
    doc_id, segs = _setup(client)
    r0 = _review(client, segs[0]["id"], {"action": "accept"}).json()
    body = client.get("/api/documents/%d/recombined" % doc_id, headers=ALICE).json()
    expected = r0["final_text"] + segs[1]["original_text"] + segs[2]["original_text"]
    assert body["text"] == expected


# --------------------------------------------------------------------------
# JSONL export
# --------------------------------------------------------------------------
def test_export_includes_kept_original_and_excludes_flagged(client):
    doc_id, segs = _setup(client)
    _review(client, segs[0]["id"], {"action": "accept"})
    _review(client, segs[1]["id"], {"action": "keep"})
    _review(client, segs[2]["id"], {"action": "flag", "flag_reason": "garbage"})

    resp = client.get("/api/documents/%d/export.jsonl" % doc_id, headers=ALICE)
    assert resp.status_code == 200
    rows = _jsonl(resp.text)
    by_seg = {r["segment_id"]: r for r in rows}

    assert segs[0]["id"] in by_seg               # accepted
    assert segs[1]["id"] in by_seg               # kept-original IS included
    assert segs[2]["id"] not in by_seg           # flagged IS excluded

    kept = by_seg[segs[1]["id"]]
    assert kept["action"] == "reject"
    assert kept["final_text"] == segs[1]["original_text"]


def test_export_row_has_all_fields(client):
    doc_id, segs = _setup(client)
    _review(client, segs[0]["id"], {"action": "edit", "final_text": "ཀ་ཁ།"})
    rows = _jsonl(client.get(
        "/api/documents/%d/export.jsonl" % doc_id, headers=ALICE).text)
    row = next(r for r in rows if r["segment_id"] == segs[0]["id"])
    for key in ("segment_id", "document_id", "original_text", "final_text",
                "action", "was_human_edited", "model_version"):
        assert key in row, key
    assert row["document_id"] == doc_id
    assert row["action"] == "edit"
    assert row["final_text"] == "ཀ་ཁ།"
    assert row["was_human_edited"] is True
    assert row["model_version"] == "fake-0"


def test_export_uses_latest_review_per_segment(client):
    doc_id, segs = _setup(client)
    # Accept, then later flag the same segment: the latest review wins, so the
    # segment is now excluded.
    _review(client, segs[0]["id"], {"action": "accept"})
    _review(client, segs[0]["id"], {"action": "flag", "flag_reason": "unsure"})
    rows = _jsonl(client.get(
        "/api/documents/%d/export.jsonl" % doc_id, headers=ALICE).text)
    assert segs[0]["id"] not in {r["segment_id"] for r in rows}


def test_export_all_spans_the_users_documents(client):
    doc1, segs1 = _setup(client)
    doc2, segs2 = _setup(client)
    _review(client, segs1[0]["id"], {"action": "accept"})
    _review(client, segs2[0]["id"], {"action": "accept"})
    rows = _jsonl(client.get("/api/export.jsonl", headers=ALICE).text)
    doc_ids = {r["document_id"] for r in rows}
    assert doc1 in doc_ids and doc2 in doc_ids


# --------------------------------------------------------------------------
# Ownership
# --------------------------------------------------------------------------
def test_recombine_and_export_are_owner_only(client):
    doc_id, segs = _setup(client, headers=ALICE)
    _review(client, segs[0]["id"], {"action": "accept"})
    assert client.get("/api/documents/%d/recombined" % doc_id, headers=BOB).status_code == 404
    assert client.get("/api/documents/%d/export.jsonl" % doc_id, headers=BOB).status_code == 404
