// Home: the first real, user-facing screen (TICKET 10).
//
//   * Greets the reviewer by name.
//   * "Continue where you left off" — jump back into an in-progress document.
//   * "My work" — the documents this reviewer currently holds, with progress.
//   * "Available documents" — the self-serve pool, with a Claim button;
//     claiming moves a document into "My work", releasing returns it.
//
// All data comes from the real backend via src/api/client.js:
//   GET /api/pool, POST /api/documents/{id}/claim, POST .../release.
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { getPool, claimDocument, releaseDocument } from "../api/client";

// --- small presentational helpers -----------------------------------------

function displayName(email) {
  if (!email) return "there";
  const local = email.split("@")[0].replace(/[._-]+/g, " ").trim();
  if (!local) return "there";
  return local.replace(/\b\w/g, (c) => c.toUpperCase());
}

function initials(email) {
  const name = displayName(email);
  const parts = name.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return (name.slice(0, 2) || "?").toUpperCase();
}

// Review progress for a document, derived from reviewed/total segments.
function progressOf(doc) {
  const total = doc.total_segments || 0;
  const reviewed = doc.reviewed_segments || 0;
  const pct = total > 0 ? Math.round((reviewed / total) * 100) : 0;
  const complete = total > 0 && reviewed >= total;
  const started = reviewed > 0;
  return { total, reviewed, pct, complete, started };
}

// Whether the model has finished preparing the document for review.
function isReviewable(doc) {
  return doc.status === "ready" || doc.status === "in_progress" || doc.status === "done";
}

function ProgressBar({ doc }) {
  const { total, reviewed, pct, complete } = progressOf(doc);
  return (
    <div className="progress-row">
      <div className="progress-track">
        <div
          className={"progress-fill" + (complete ? " done" : "")}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="progress-label">
        {total > 0 ? `${reviewed} / ${total} segments reviewed` : "No segments yet"}
      </span>
    </div>
  );
}

function WorkStatusPill({ doc }) {
  const { complete, started } = progressOf(doc);
  if (complete) return <span className="pill done">Done</span>;
  if (started) return <span className="pill progress">In progress</span>;
  if (!isReviewable(doc)) return <span className="pill pending">Preparing</span>;
  return <span className="pill ready">Not started</span>;
}

// --- cards ------------------------------------------------------------------

function MyWorkCard({ doc, busy, onOpen, onRelease }) {
  return (
    <div className="card doc-card">
      <div className="doc-head">
        <span className="doc-title">{doc.title}</span>
        <WorkStatusPill doc={doc} />
      </div>
      <ProgressBar doc={doc} />
      <div className="card-actions">
        <button
          className="btn primary sm"
          onClick={() => onOpen(doc)}
          disabled={!isReviewable(doc)}
          title={isReviewable(doc) ? "Open to review" : "Still being prepared by the model"}
        >
          {progressOf(doc).started ? "Continue" : "Start reviewing"}
        </button>
        <button className="btn ghost sm" onClick={() => onRelease(doc)} disabled={busy}>
          {busy ? "Releasing…" : "Release"}
        </button>
      </div>
    </div>
  );
}

function PoolCard({ doc, busy, onClaim }) {
  const heldByOther = doc.claimed && !doc.claimed_by_me;
  return (
    <div className="card doc-card">
      <div className="doc-head">
        <span className="doc-title">{doc.title}</span>
        {heldByOther ? (
          <span className="pill held">In use</span>
        ) : isReviewable(doc) ? (
          <span className="pill ready">Ready</span>
        ) : (
          <span className="pill pending">Preparing</span>
        )}
      </div>
      <div className="doc-meta">
        {doc.total_segments || 0} segment{doc.total_segments === 1 ? "" : "s"}
        {heldByOther && doc.claimed_by ? ` · held by ${doc.claimed_by}` : ""}
      </div>
      <div className="card-actions">
        <button
          className="btn primary sm"
          onClick={() => onClaim(doc)}
          disabled={busy || heldByOther}
          title={heldByOther ? "Another reviewer is holding this document" : "Claim this document"}
        >
          {busy ? "Claiming…" : heldByOther ? "Unavailable" : "Claim"}
        </button>
      </div>
    </div>
  );
}

// --- screen -----------------------------------------------------------------

export default function Home() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [documents, setDocuments] = useState(null); // null = not loaded yet
  const [error, setError] = useState(null);
  const [busyId, setBusyId] = useState(null);

  const load = useCallback(async () => {
    try {
      const docs = await getPool();
      setDocuments(docs);
      setError(null);
    } catch (e) {
      setError(e?.message || "Could not load the document pool.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const { mine, available, resume } = useMemo(() => {
    const docs = documents || [];
    const mine = docs.filter((d) => d.claimed_by_me);
    const available = docs.filter((d) => !d.claimed);
    // "Continue where you left off": the most recently claimed document that
    // has actually been started but isn't finished. A freshly-claimed doc with
    // no progress is a "start", not a "continue", so it doesn't surface here.
    const byRecent = [...mine].sort(
      (a, b) => (b.claimed_at || "").localeCompare(a.claimed_at || "")
    );
    const resume = byRecent.find((d) => {
      const p = progressOf(d);
      return p.started && !p.complete && isReviewable(d);
    }) || null;
    return { mine, available, resume };
  }, [documents]);

  const openReview = useCallback(
    (doc) => navigate(`/review?doc=${doc.id}`),
    [navigate]
  );

  const onClaim = useCallback(
    async (doc) => {
      setBusyId(doc.id);
      setError(null);
      try {
        await claimDocument(doc.id);
        await load();
      } catch (e) {
        if (e?.status === 409) {
          setError(`"${doc.title}" was just claimed by someone else.`);
          await load();
        } else {
          setError(e?.message || "Could not claim the document.");
        }
      } finally {
        setBusyId(null);
      }
    },
    [load]
  );

  const onRelease = useCallback(
    async (doc) => {
      setBusyId(doc.id);
      setError(null);
      try {
        await releaseDocument(doc.id);
        await load();
      } catch (e) {
        setError(e?.message || "Could not release the document.");
        await load();
      } finally {
        setBusyId(null);
      }
    },
    [load]
  );

  const loading = documents === null && !error;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark">T</span>
            <span>TiSpell</span>
          </div>
          <div className="topbar-right">
            <span className="user-chip">
              <span className="avatar">{initials(user.email)}</span>
              <span className="user-email">{user.email}</span>
              <span className={"role-badge" + (user.is_admin ? " admin" : "")}>
                {user.is_admin ? "Admin" : "Reviewer"}
              </span>
            </span>
            <button className="btn ghost sm" onClick={logout}>Log out</button>
          </div>
        </div>
      </header>

      <main className="page">
        <div className="hero">
          <h1>Welcome back, {displayName(user.email)} 👋</h1>
          <p>Review Tibetan spelling suggestions, one document at a time.</p>
        </div>

        {error && <div className="banner error" role="alert">{error}</div>}

        {loading ? (
          <div className="grid">
            <div className="skeleton" />
            <div className="skeleton" />
            <div className="skeleton" />
          </div>
        ) : (
          <>
            {resume && (
              <section className="section" aria-label="continue">
                <div className="resume-card">
                  <div>
                    <div className="eyebrow">Continue where you left off</div>
                    <div className="doc-title">{resume.title}</div>
                    <div style={{ maxWidth: 360 }}>
                      <ProgressBar doc={resume} />
                    </div>
                  </div>
                  <button
                    className="btn primary"
                    onClick={() => openReview(resume)}
                    disabled={!isReviewable(resume)}
                  >
                    Resume review →
                  </button>
                </div>
              </section>
            )}

            <section className="section" aria-label="my-work">
              <div className="section-head">
                <h2>My work</h2>
                <span className="count">{mine.length} claimed</span>
              </div>
              {mine.length === 0 ? (
                <div className="empty">
                  <span className="emoji">📥</span>
                  You haven't claimed any documents yet. Grab one from the pool below to get started.
                </div>
              ) : (
                <div className="grid">
                  {mine.map((doc) => (
                    <MyWorkCard
                      key={doc.id}
                      doc={doc}
                      busy={busyId === doc.id}
                      onOpen={openReview}
                      onRelease={onRelease}
                    />
                  ))}
                </div>
              )}
            </section>

            <section className="section" aria-label="pool">
              <div className="section-head">
                <h2>Available documents</h2>
                <span className="count">{available.length} in the pool</span>
              </div>
              {available.length === 0 ? (
                <div className="empty">
                  <span className="emoji">✅</span>
                  The pool is empty — every document has been claimed. Nice work!
                </div>
              ) : (
                <div className="grid">
                  {available.map((doc) => (
                    <PoolCard
                      key={doc.id}
                      doc={doc}
                      busy={busyId === doc.id}
                      onClaim={onClaim}
                    />
                  ))}
                </div>
              )}
            </section>

            {user.is_admin && (
              <section className="section">
                <button className="link-btn" onClick={() => navigate("/admin")}>
                  Go to the admin panel →
                </button>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}
