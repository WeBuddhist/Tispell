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

from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import auth
from .corrector import Corrector, default_corrector
from .db.engine import health_check, make_sessionmaker
from .db.models import User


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
    OAuth callback (a later ticket) populates; absent that, the request is not
    signed in (401). Otherwise it falls back to a dev-login user whose email is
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

    # The session middleware backs Auth0's OAuth flow (added by a later ticket).
    if auth.auth0_enabled() and auth.session_secret():
        from starlette.middleware.sessions import SessionMiddleware
        app.add_middleware(SessionMiddleware, secret_key=auth.session_secret())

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
