"""The FastAPI application: the bootable walking skeleton.

Run it locally with::

    DATABASE_URL=postgresql://tispell:tispell@127.0.0.1:5433/tispell \
        uvicorn tispell.app:app --reload

``create_app`` is an application factory so tests can inject a disposable
session factory and the fake corrector. A process-wide ``app`` instance (bound
to the env-configured database and the default corrector) is exported for
uvicorn.

Endpoints in this ticket:
* ``GET /health``   — liveness + DB round-trip (no auth).
* ``GET /api/me``   — the current user and role, via the ``get_current_user``
  seam (Auth0 when configured, else a dev-login fallback user).
"""
from __future__ import annotations

import json
import os
from typing import Optional
from urllib.parse import urlencode

from fastapi import (BackgroundTasks, Depends, FastAPI, File, Form,
                     HTTPException, Request, UploadFile)
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from . import auth
from .claims import (ClaimConflict, claim_document, pool, release_document)
from .corrector import Corrector, default_corrector
from .db.engine import health_check, make_sessionmaker
from .db.models import Document, Segment, User
from .ingest import MAX_DOCUMENT_BYTES, IngestError, ingest_document
from .precompute import run_precompute, scored_segment_count
from .reviews import (ReviewError, latest_review_for, review_as_dict,
                      submit_review)
from .export import export_rows, recombined_text


def _jsonl_response(rows, filename: str) -> Response:
    """Serialise export rows as a downloadable JSONL (one JSON object per line)."""
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    if body:
        body += "\n"
    return Response(
        content=body,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="%s"' % filename},
    )


# --------------------------------------------------------------------------
# The current-user seam
# --------------------------------------------------------------------------
def get_or_create_user(session: Session, email: str, role: str) -> User:
    """Upsert a user by email and keep their role in step with config."""
    user = session.execute(
        select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        user = User(email=email, role=role)
        session.add(user)
        session.flush()
    elif user.role != role:
        user.role = role
        session.flush()
    return user


def get_current_user(session: Session, request: Request) -> User:
    """Identity seam for the platform.

    When Auth0 is configured, identity comes from the signed session that the
    OAuth callback (``GET /callback``) populates; absent that, the request is
    not signed in (401). Otherwise it falls back to a dev-login user whose email is
    taken from the ``X-Dev-User-Email`` header, then ``TISPELL_DEV_USER_EMAIL``,
    then ``dev@local``. The role is (re)derived from ``TISPELL_ADMIN_EMAILS`` on
    every call, so membership changes take effect without editing the DB.
    """
    if auth.auth0_enabled():
        identity = request.scope.get("session") or {}
        email = (identity.get("user") or {}).get("email") if isinstance(
            identity.get("user"), dict) else identity.get("email")
        if not email:
            raise HTTPException(status_code=401, detail="Not signed in")
    else:
        email = auth.dev_user_email(request.headers.get(auth.DEV_USER_HEADER, ""))

    role = auth.role_for_email(email)
    return get_or_create_user(session, email=email, role=role)


def _require_user(session: Session, request: Request) -> User:
    """The current authenticated user, or raise 401."""
    return get_current_user(session, request)


def _require_admin(session: Session, request: Request) -> User:
    """The current user, or raise 403 if they are not an admin."""
    user = _require_user(session, request)
    if user.role != auth.ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


# --------------------------------------------------------------------------
# App factory
# --------------------------------------------------------------------------
def create_app(session_factory: Optional[sessionmaker] = None,
               corrector: Optional[Corrector] = None) -> FastAPI:
    """Build the app.

    ``session_factory`` defaults to the lazily-created env-bound factory; pass a
    disposable one (e.g. bound to in-memory SQLite) in tests. ``corrector``
    defaults to the deterministic fake.
    """
    app = FastAPI(title="TiSpell v2", version="0.2.0")
    app.state.session_factory = session_factory
    app.state.corrector = corrector or default_corrector()

    # Auth0 (a Regular Web App, Authorization Code flow). Mounted ONLY when the
    # three AUTH0_* vars AND a session secret are set; otherwise the dev-login
    # fallback stands and none of the /login /callback /logout routes exist.
    if auth.auth0_enabled() and auth.session_secret():
        from starlette.middleware.sessions import SessionMiddleware
        from authlib.integrations.starlette_client import OAuth

        app.add_middleware(SessionMiddleware, secret_key=auth.session_secret())

        _cfg = auth.auth0_config()
        _domain = _cfg["domain"]
        _oauth = OAuth()
        _oauth.register(
            "auth0",
            client_id=_cfg["client_id"],
            client_secret=_cfg["client_secret"],
            # Explicit endpoints, so a login does not pay for an OIDC discovery
            # round-trip and the /login redirect can be built offline.
            access_token_url="https://%s/oauth/token" % _domain,
            authorize_url="https://%s/authorize" % _domain,
            userinfo_endpoint="https://%s/userinfo" % _domain,
            jwks_uri="https://%s/.well-known/jwks.json" % _domain,
            client_kwargs={"scope": "openid profile email"},
        )
        app.state.oauth = _oauth

        def _return_to(request: Request) -> str:
            """Absolute URL Auth0 sends the browser back to after logout."""
            return (os.environ.get("AUTH0_LOGOUT_RETURN_URL") or "").strip() \
                or str(request.base_url)

        @app.get("/login")
        async def login(request: Request):
            """Hand the browser to Auth0's Universal Login."""
            redirect_uri = _cfg["callback_url"] or str(request.url_for("callback"))
            return await _oauth.auth0.authorize_redirect(request, redirect_uri)

        @app.get("/callback")
        async def callback(request: Request):
            """Auth0 redirects here with a code; exchange it, record the email."""
            try:
                token = await _oauth.auth0.authorize_access_token(request)
            except Exception as exc:  # noqa: BLE001 - surface any OAuth failure as 401
                raise HTTPException(status_code=401,
                                    detail="Auth0 login failed") from exc
            userinfo = token.get("userinfo")
            if not userinfo:
                userinfo = await _oauth.auth0.userinfo(token=token)
            email = ((userinfo or {}).get("email") or "").strip()
            if not email:
                raise HTTPException(status_code=401, detail="Auth0 returned no email")
            # get_current_user reads request.session["user"]["email"].
            request.session["user"] = {"email": email, "name": userinfo.get("name")}
            return RedirectResponse(url="/")

        @app.get("/logout")
        async def logout(request: Request):
            """Clear our session, then clear Auth0's and return to the app."""
            request.session.clear()
            params = urlencode({"client_id": _cfg["client_id"],
                                "returnTo": _return_to(request)})
            return RedirectResponse(url="https://%s/v2/logout?%s" % (_domain, params))

    def _factory() -> sessionmaker:
        factory = app.state.session_factory
        if factory is None:
            from .db.engine import get_sessionmaker
            factory = get_sessionmaker()
        return factory

    def get_db(request: Request):
        session = _factory()()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @app.get("/health")
    def health() -> dict:
        factory = app.state.session_factory
        engine = None
        if factory is not None:
            probe = factory()
            try:
                engine = probe.get_bind()
            finally:
                probe.close()
        return {"status": "ok", "database": health_check(engine)}

    @app.post("/api/documents", status_code=201)
    async def upload_document(request: Request,
                              background_tasks: BackgroundTasks,
                              file: UploadFile = File(...),
                              title: str = Form(...),
                              session: Session = Depends(get_db)) -> dict:
        """Any signed-in user uploads a .txt/.json document of their own.

        Returns immediately with status ``new``; model pre-compute runs in a
        background task that fills each segment's suggestion and flips the
        document to ``ready``. Clients poll ``GET /api/documents/{id}/status``.
        The document is owned by the uploader and only they see it.
        """
        user = _require_user(session, request)
        data = await file.read()
        if len(data) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="File is too large.")
        try:
            document = ingest_document(
                session, title=title, filename=file.filename or "",
                data=data, uploaded_by=user.id)
        except IngestError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        count = int(session.execute(
            select(func.count(Segment.id))
            .where(Segment.document_id == document.id)).scalar_one())
        document_id = document.id
        doc_title = document.title
        doc_status = document.status
        # Commit the document + segments NOW, before scheduling pre-compute. The
        # background task opens its OWN session and looks the document up by id;
        # committing here guarantees the row is visible when the task runs.
        # (Relying on the request's end-of-handler commit is racy: it can land
        # after the task has already started and the lookup fails — the
        # "document not found" race.)
        session.commit()
        background_tasks.add_task(
            run_precompute, _factory(), app.state.corrector, document_id)
        return {
            "id": document_id,
            "title": doc_title,
            "status": doc_status,
            "segment_count": count,
        }

    @app.get("/api/documents/{document_id}/status")
    def read_document_status(document_id: int, request: Request,
                             session: Session = Depends(get_db)) -> dict:
        """Lightweight poll endpoint: a document's pre-compute status + progress.

        Clients poll this after upload until ``status == "ready"`` (or
        ``"failed"``). ``scored`` / ``segment_count`` give coarse progress.
        """
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        segment_count = session.execute(
            select(func.count(Segment.id))
            .where(Segment.document_id == document_id)).scalar_one()
        return {
            "id": document.id,
            "title": document.title,
            "status": document.status,
            "segment_count": int(segment_count),
            "scored": scored_segment_count(session, document_id),
        }

    @app.post("/api/documents/{document_id}/rescore")
    def rescore_document(document_id: int, request: Request,
                         background_tasks: BackgroundTasks,
                         session: Session = Depends(get_db)) -> dict:
        """Re-run pre-compute on your own document. Only unreviewed segments are
        refilled; already-reviewed segments keep their human-touched fields."""
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        background_tasks.add_task(
            run_precompute, _factory(), app.state.corrector, document.id)
        return {"id": document.id, "status": document.status, "rescoring": True}

    @app.get("/api/documents/{document_id}/segments")
    def read_segments(document_id: int, request: Request,
                      session: Session = Depends(get_db)) -> dict:
        """Read a document's segments back, in order."""
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        segments = session.execute(
            select(Segment).where(Segment.document_id == document_id)
            .order_by(Segment.index)).scalars().all()
        return {
            "document": {
                "id": document.id,
                "title": document.title,
                "status": document.status,
            },
            "segments": [
                {
                    "id": s.id,
                    "index": s.index,
                    "char_start": s.char_start,
                    "char_end": s.char_start + len(s.original_text),
                    "original_text": s.original_text,
                    "tispell_output": s.tispell_output,
                    "confidence": s.confidence,
                    "model_version": s.model_version,
                    # The caller's latest review of this segment, if any, so the
                    # review screen can resume where they left off.
                    "my_review": review_as_dict(
                        latest_review_for(session, s.id, user.id)),
                }
                for s in segments
            ],
        }

    @app.get("/api/pool")
    def read_pool(request: Request,
                  session: Session = Depends(get_db)) -> dict:
        """The self-serve pool: every document with claim state + progress.

        Any authenticated reviewer. Reading the pool lazily auto-releases any
        claims that have gone stale, so an abandoned document shows as
        available again.
        """
        user = _require_user(session, request)
        return {"documents": pool(session, user.id)}

    @app.post("/api/documents/{document_id}/claim")
    def claim(document_id: int, request: Request,
              session: Session = Depends(get_db)) -> dict:
        """Claim a whole document for the current reviewer.

        403-free for annotators — anyone signed in may claim from the pool.
        404 if the document does not exist, 409 if another reviewer holds it.
        Claiming a document you already hold refreshes it (idempotent).
        """
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        try:
            held = claim_document(session, document_id, user.id)
        except ClaimConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        return {
            "document_id": held.document_id,
            "holder": user.email,
            "claimed_by_me": True,
            "claimed_at": held.claimed_at.isoformat() if held.claimed_at else None,
            "last_active_at": (held.last_active_at.isoformat()
                               if held.last_active_at else None),
        }

    @app.post("/api/documents/{document_id}/release")
    def release(document_id: int, request: Request,
                session: Session = Depends(get_db)) -> dict:
        """Release a document the current reviewer holds, back to the pool.

        404 if the document does not exist or is not currently claimed, 403 if
        it is held by a different reviewer.
        """
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        try:
            release_document(session, document_id, user.id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        return {"document_id": document_id, "released": True}

    @app.post("/api/segments/{segment_id}/review", status_code=201)
    async def review_segment(segment_id: int, request: Request,
                             session: Session = Depends(get_db)) -> dict:
        """Record one review action on a segment (append-only).

        Body: ``{"action": "accept"|"edit"|"keep"|"flag", "final_text"?,
        "flag_reason"?}``. Owner-only (the segment's document must belong to the
        caller). Every call inserts a new ``reviews`` row; a segment can be
        re-reviewed, which appends another row rather than overwriting.
        """
        user = _require_user(session, request)
        segment = session.get(Segment, segment_id)
        if segment is None:
            raise HTTPException(status_code=404, detail="Segment not found")
        document = session.get(Document, segment.document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Segment not found")

        try:
            body = await request.json()
        except Exception:  # noqa: BLE001 - any malformed/empty body is a 422 below
            body = {}
        if not isinstance(body, dict):
            body = {}

        # Keep the reviewer's claim fresh (idempotent for the owner); this also
        # bumps last_active_at so the document isn't swept mid-review.
        try:
            claim_document(session, document.id, user.id)
        except ClaimConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc))

        try:
            review = submit_review(
                session, segment, user.id,
                action=body.get("action"),
                final_text=body.get("final_text"),
                flag_reason=body.get("flag_reason"))
        except ReviewError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        # First review moves a ready document into review; never go backwards.
        if document.status == "ready":
            document.status = "in_progress"
        return review_as_dict(review)

    @app.get("/api/documents/{document_id}/recombined")
    def recombined(document_id: int, request: Request,
                   session: Session = Depends(get_db)) -> dict:
        """The document rebuilt from its reviewed segments' golden text.

        Owner-only. Each segment contributes its latest review's ``final_text``
        (or the original where not yet reviewed), joined in index order.
        """
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        return {
            "document_id": document.id,
            "title": document.title,
            "text": recombined_text(session, document.id, user.id),
        }

    @app.get("/api/documents/{document_id}/export.jsonl")
    def export_document(document_id: int, request: Request,
                        session: Session = Depends(get_db)) -> Response:
        """Download this document's reviewed segments as JSONL (owner-only).

        One line per reviewed segment; kept-original rows are included and
        flagged segments excluded.
        """
        user = _require_user(session, request)
        document = session.get(Document, document_id)
        if document is None or document.uploaded_by != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        rows = export_rows(session, [document.id], user.id)
        return _jsonl_response(rows, "document-%d.jsonl" % document.id)

    @app.get("/api/export.jsonl")
    def export_all(request: Request,
                   session: Session = Depends(get_db)) -> Response:
        """Download ALL of the caller's reviewed segments as one JSONL corpus."""
        user = _require_user(session, request)
        doc_ids = list(session.execute(
            select(Document.id).where(Document.uploaded_by == user.id)
        ).scalars().all())
        rows = export_rows(session, doc_ids, user.id)
        return _jsonl_response(rows, "tispell-export.jsonl")

    @app.get("/api/me")
    def me(request: Request, session: Session = Depends(get_db)) -> dict:
        user = get_current_user(session, request)
        return {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "is_admin": user.role == auth.ROLE_ADMIN,
            "reliability_score": user.reliability_score,
            "auth0_enabled": auth.auth0_enabled(),
        }

    return app


# Exported for ``uvicorn tispell.app:app`` in prod/dev.
app = create_app()
