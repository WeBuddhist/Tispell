"""HTTP-seam tests for ticket 02: upload -> read-back, via TestClient.

Each test uses the disposable in-memory DB from conftest. The admin identity is
driven through the dev-login seam: an admin email on the allow-list plus the
``X-Dev-User-Email`` header.
"""
from __future__ import annotations

import io
import json
import zipfile

import pytest

from tispell.auth import DEV_USER_HEADER

ADMIN = {DEV_USER_HEADER: "admin@example.com"}
ANNOTATOR = {DEV_USER_HEADER: "annotator@example.com"}


@pytest.fixture(autouse=True)
def _admin_allowlist(monkeypatch):
    monkeypatch.setenv("TISPELL_ADMIN_EMAILS", "admin@example.com")


def _upload(client, name, data, title="A document", headers=ADMIN):
    return client.post(
        "/api/documents",
        files={"file": (name, data.encode("utf-8") if isinstance(data, str) else data)},
        data={"title": title},
        headers=headers,
    )


def test_admin_uploads_txt_and_reads_back_in_order(client):
    text = "ང་ནི་སློབ་མ་ཡིན།བོད་སྐད་སྦྱོང་གི་ཡོད།དགེ་རྒན་རེད།"
    up = _upload(client, "doc.txt", text)
    assert up.status_code == 201
    body = up.json()
    assert body["title"] == "A document"
    assert body["status"] == "new"
    assert body["segment_count"] == 3
    doc_id = body["id"]

    read = client.get("/api/documents/%d/segments" % doc_id, headers=ADMIN)
    assert read.status_code == 200
    segs = read.json()["segments"]
    assert [s["index"] for s in segs] == [0, 1, 2]
    assert all(s["original_text"].endswith("།") for s in segs)
    # Ticket 03: the upload background task has pre-computed each segment's
    # suggestion/confidence/model_version by the time the read-back happens.
    assert all(s["tispell_output"] is not None for s in segs)
    assert all(s["model_version"] == "fake-0" for s in segs)
    assert all(0.0 <= s["confidence"] <= 1.0 for s in segs)
    # Exact recombination from the persisted segments.
    assert "".join(s["original_text"] for s in segs) == text
    # char_start offsets are contiguous and correct.
    offset = 0
    for s in segs:
        assert s["char_start"] == offset
        offset = s["char_end"]


def test_upload_json_array_of_strings(client):
    lines = ["ཀ།", "ཁ།", "ག།"]
    up = _upload(client, "doc.json", json.dumps(lines))
    assert up.status_code == 201
    doc_id = up.json()["id"]
    segs = client.get("/api/documents/%d/segments" % doc_id, headers=ADMIN).json()["segments"]
    assert "".join(s["original_text"] for s in segs) == "\n".join(lines)


def test_upload_json_array_of_objects(client):
    payload = [{"id": 10, "text": "ཀ།"}, {"id": 11, "text": "ཁ།"}]
    up = _upload(client, "doc.json", json.dumps(payload))
    assert up.status_code == 201
    doc_id = up.json()["id"]
    segs = client.get("/api/documents/%d/segments" % doc_id, headers=ADMIN).json()["segments"]
    assert [s["original_text"] for s in segs] == ["ཀ།", "\nཁ།"]


def test_overlong_span_triggers_newline_fallback(client, monkeypatch):
    monkeypatch.setenv("TISPELL_MAX_SEGMENT_CHARS", "20")
    line = "ཨ" * 10
    text = "\n".join([line, line, line])  # 32 chars, no shad
    up = _upload(client, "long.txt", text)
    assert up.status_code == 201
    assert up.json()["segment_count"] == 3
    doc_id = up.json()["id"]
    segs = client.get("/api/documents/%d/segments" % doc_id, headers=ADMIN).json()["segments"]
    assert all(len(s["original_text"]) <= 20 for s in segs)
    assert "".join(s["original_text"] for s in segs) == text


def test_any_user_can_upload_their_own_document(client):
    # Grammarly-style: any signed-in user (not just admins) uploads their own.
    up = _upload(client, "doc.txt", "ཀ།ཁ།", headers=ANNOTATOR)
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    # The uploader can read it back.
    mine = client.get("/api/documents/%d/segments" % doc_id, headers=ANNOTATOR)
    assert mine.status_code == 200
    # But another user cannot see someone else's document (private).
    theirs = client.get("/api/documents/%d/segments" % doc_id, headers=ADMIN)
    assert theirs.status_code == 404


def test_unsupported_file_type_is_422(client):
    up = _upload(client, "doc.pdf", "ཀ།")
    assert up.status_code == 422


def test_empty_document_is_422(client):
    up = _upload(client, "doc.txt", "")
    assert up.status_code == 422


def test_read_missing_document_is_404(client):
    assert client.get("/api/documents/999/segments", headers=ADMIN).status_code == 404


def _docx_bytes(paragraphs):
    """A minimal .docx: a zip whose word/document.xml holds the paragraphs."""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(
        "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % p for p in paragraphs)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document %s><w:body>%s</w:body></w:document>' % (ns, body))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def test_upload_docx_extracts_text_and_segments(client):
    data = _docx_bytes(["ང་ནི་སློབ་མ་ཡིན།", "བོད་སྐད་སྦྱོང་གི་ཡོད།"])
    up = _upload(client, "essay.docx", data)
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    segs = client.get(
        "/api/documents/%d/segments" % doc_id, headers=ADMIN).json()["segments"]
    text = "".join(s["original_text"] for s in segs)
    # Both paragraphs' Tibetan survived the .docx extraction.
    assert "ང་ནི་སློབ་མ་ཡིན།" in text
    assert "བོད་སྐད་སྦྱོང་གི་ཡོད།" in text


def test_upload_non_docx_zip_is_422(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("notes.txt", "hello")  # a zip, but not a Word document
    up = _upload(client, "fake.docx", buf.getvalue())
    assert up.status_code == 422
