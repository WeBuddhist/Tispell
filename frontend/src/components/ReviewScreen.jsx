// ReviewScreen (TICKET 09) — the main annotator screen.
//
// Review a document segment by segment against the real review API, fast and
// keyboard-first:
//   * a = accept the model's suggestion, e = edit, k = keep the original,
//     f = flag (then 1/2/3 pick a reason), ← / → move between segments.
//   * In edit mode: ⌘/Ctrl+Enter confirms, Esc cancels.
// Each action POSTs to /api/segments/{id}/review and the screen auto-advances.
// You can go back to a reviewed segment and change your answer (append-only on
// the backend, so history is preserved).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { getDocumentSegments, submitReview } from "../api/client";

const FLAG_REASONS = [
  { key: "1", value: "not-tibetan", label: "Not Tibetan" },
  { key: "2", value: "garbage", label: "Garbage / unreadable" },
  { key: "3", value: "unsure", label: "Unsure" },
];

// Char-level diff (LCS) of original vs suggestion, as runs of equal/del/ins.
// Guarded against pathological sizes — segments are short, but be safe.
function computeDiff(a, b) {
  if (a === b) return [{ type: "equal", text: a }];
  const n = a.length;
  const m = b.length;
  if (n * m > 250000) {
    return [{ type: "del", text: a }, { type: "ins", text: b }];
  }
  const dp = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const parts = [];
  const push = (type, ch) => {
    const last = parts[parts.length - 1];
    if (last && last.type === type) last.text += ch;
    else parts.push({ type, text: ch });
  };
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { push("equal", a[i]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { push("del", a[i]); i++; }
    else { push("ins", b[j]); j++; }
  }
  while (i < n) { push("del", a[i]); i++; }
  while (j < m) { push("ins", b[j]); j++; }
  return parts;
}

function Suggestion({ parts }) {
  return (
    <span className="tib">
      {parts
        .filter((p) => p.type !== "del")
        .map((p, i) =>
          p.type === "ins" ? <ins key={i} className="diff-ins">{p.text}</ins> : <span key={i}>{p.text}</span>
        )}
    </span>
  );
}

function Original({ parts }) {
  return (
    <span className="tib">
      {parts
        .filter((p) => p.type !== "ins")
        .map((p, i) =>
          p.type === "del" ? <del key={i} className="diff-del">{p.text}</del> : <span key={i}>{p.text}</span>
        )}
    </span>
  );
}

function actionLabel(review) {
  if (!review) return null;
  switch (review.action) {
    case "accept": return "Accepted suggestion";
    case "edit": return "Edited";
    case "reject": return "Kept original";
    case "flag": return `Flagged${review.flag_reason ? ` · ${review.flag_reason}` : ""}`;
    default: return review.action;
  }
}

export default function ReviewScreen() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const docId = params.get("doc");

  const [doc, setDoc] = useState(null);
  const [segments, setSegments] = useState(null); // null = loading
  const [error, setError] = useState(null);
  const [idx, setIdx] = useState(0);
  const [mode, setMode] = useState("view"); // view | edit | flag
  const [editText, setEditText] = useState("");
  const [busy, setBusy] = useState(false);
  const editRef = useRef(null);

  useEffect(() => {
    let alive = true;
    if (!docId) { setError("No document selected."); setSegments([]); return; }
    getDocumentSegments(docId)
      .then((data) => {
        if (!alive) return;
        setDoc(data.document);
        setSegments(data.segments);
        // Resume at the first un-reviewed segment, if any.
        const firstUnreviewed = data.segments.findIndex((s) => !s.my_review);
        setIdx(firstUnreviewed >= 0 ? firstUnreviewed : 0);
      })
      .catch((e) => alive && setError(e?.message || "Could not load the document."));
    return () => { alive = false; };
  }, [docId]);

  const current = segments && segments.length > 0 ? segments[idx] : null;
  const suggestion = current && current.tispell_output != null
    ? current.tispell_output : current && current.original_text;
  const diff = useMemo(
    () => (current ? computeDiff(current.original_text, suggestion) : []),
    [current, suggestion]
  );
  const hasChange = diff.some((p) => p.type !== "equal");
  const reviewedCount = useMemo(
    () => (segments || []).filter((s) => s.my_review).length,
    [segments]
  );

  const go = useCallback((next) => {
    setMode("view");
    setIdx((i) => Math.max(0, Math.min((segments?.length || 1) - 1, next)));
  }, [segments]);

  const applyReview = useCallback((segmentId, review) => {
    setSegments((segs) =>
      segs.map((s) => (s.id === segmentId ? { ...s, my_review: review } : s))
    );
  }, []);

  const send = useCallback(async (payload, advance = true) => {
    if (!current || busy) return;
    setBusy(true);
    setError(null);
    try {
      const review = await submitReview(current.id, payload);
      applyReview(current.id, review);
      setMode("view");
      if (advance && idx < (segments.length - 1)) setIdx(idx + 1);
    } catch (e) {
      setError(e?.message || "Could not save your review.");
    } finally {
      setBusy(false);
    }
  }, [current, busy, idx, segments, applyReview]);

  const startEdit = useCallback(() => {
    if (!current) return;
    const seed = current.my_review?.final_text ?? suggestion ?? current.original_text;
    setEditText(seed);
    setMode("edit");
  }, [current, suggestion]);

  useEffect(() => {
    if (mode === "edit" && editRef.current) {
      editRef.current.focus();
      editRef.current.select();
    }
  }, [mode]);

  // Keyboard-first control.
  useEffect(() => {
    function onKey(e) {
      if (!current) return;
      if (mode === "edit") {
        if (e.key === "Escape") { e.preventDefault(); setMode("view"); }
        else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
          e.preventDefault();
          if (editText.trim()) send({ action: "edit", final_text: editText });
        }
        return;
      }
      if (mode === "flag") {
        const r = FLAG_REASONS.find((x) => x.key === e.key);
        if (r) { e.preventDefault(); send({ action: "flag", flag_reason: r.value }); }
        else if (e.key === "Escape") { e.preventDefault(); setMode("view"); }
        return;
      }
      switch (e.key) {
        case "a": case "A": e.preventDefault(); send({ action: "accept" }); break;
        case "k": case "K": e.preventDefault(); send({ action: "keep" }); break;
        case "e": case "E": e.preventDefault(); startEdit(); break;
        case "f": case "F": e.preventDefault(); setMode("flag"); break;
        case "ArrowRight": e.preventDefault(); go(idx + 1); break;
        case "ArrowLeft": e.preventDefault(); go(idx - 1); break;
        default: break;
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, mode, editText, idx, send, startEdit, go]);

  if (error && !segments) {
    return (
      <main className="review-wrap">
        <div className="banner error" role="alert">{error}</div>
        <Link className="btn ghost sm" to="/">← Home</Link>
      </main>
    );
  }
  if (segments === null) {
    return <main className="review-wrap"><div className="skeleton" /></main>;
  }
  if (segments.length === 0) {
    return (
      <main className="review-wrap">
        <p>This document has no segments to review.</p>
        <Link className="btn ghost sm" to="/">← Home</Link>
      </main>
    );
  }

  const total = segments.length;

  return (
    <main className="review-wrap">
      <header className="review-top">
        <button className="btn ghost sm" onClick={() => navigate("/")}>← Home</button>
        <div className="review-doc-title">{doc?.title}</div>
        <div className="review-progress">
          Segment {idx + 1} / {total} · {reviewedCount} reviewed
        </div>
      </header>

      <div className="review-track">
        <div className="progress-fill" style={{ width: `${Math.round((reviewedCount / total) * 100)}%` }} />
      </div>

      {error && <div className="banner error" role="alert">{error}</div>}

      <section className="review-card card">
        <div className="seg-label">Original</div>
        <div className="seg-text"><Original parts={diff} /></div>

        <div className="seg-label">
          Suggestion
          {current.confidence != null && (
            <span className="confidence"> · {Math.round(current.confidence * 100)}% confident</span>
          )}
        </div>
        <div className="seg-text">
          {hasChange ? <Suggestion parts={diff} /> : <span className="tib muted">No change suggested — same as original.</span>}
        </div>

        {current.my_review && (
          <div className="seg-answered">✓ {actionLabel(current.my_review)}</div>
        )}

        {mode === "edit" && (
          <div className="edit-box">
            <textarea
              ref={editRef}
              className="tib edit-area"
              value={editText}
              onChange={(e) => setEditText(e.target.value)}
              rows={2}
            />
            <div className="edit-actions">
              <button className="btn primary sm" disabled={busy || !editText.trim()}
                onClick={() => editText.trim() && send({ action: "edit", final_text: editText })}>
                Confirm edit (⌘↵)
              </button>
              <button className="btn ghost sm" onClick={() => setMode("view")}>Cancel (Esc)</button>
            </div>
          </div>
        )}

        {mode === "flag" && (
          <div className="flag-box">
            <div className="flag-prompt">Flag this segment as…</div>
            <div className="flag-reasons">
              {FLAG_REASONS.map((r) => (
                <button key={r.value} className="btn ghost sm" disabled={busy}
                  onClick={() => send({ action: "flag", flag_reason: r.value })}>
                  <kbd>{r.key}</kbd> {r.label}
                </button>
              ))}
              <button className="btn ghost sm" onClick={() => setMode("view")}>Cancel (Esc)</button>
            </div>
          </div>
        )}
      </section>

      {mode === "view" && (
        <div className="review-actions">
          <button className="btn primary" disabled={busy} onClick={() => send({ action: "accept" })}>
            <kbd>A</kbd> Accept
          </button>
          <button className="btn" disabled={busy} onClick={startEdit}>
            <kbd>E</kbd> Edit
          </button>
          <button className="btn" disabled={busy} onClick={() => send({ action: "keep" })}>
            <kbd>K</kbd> Keep original
          </button>
          <button className="btn" disabled={busy} onClick={() => setMode("flag")}>
            <kbd>F</kbd> Flag
          </button>
        </div>
      )}

      <nav className="review-nav">
        <button className="btn ghost sm" disabled={idx === 0} onClick={() => go(idx - 1)}>
          <kbd>←</kbd> Previous
        </button>
        <span className="legend">A accept · E edit · K keep · F flag · ← → move</span>
        <button className="btn ghost sm" disabled={idx === total - 1} onClick={() => go(idx + 1)}>
          Next <kbd>→</kbd>
        </button>
      </nav>
    </main>
  );
}
