// ReviewScreen (TICKET 09, book view) — review a document in context.
//
// The whole document is shown as flowing text so the annotator keeps the
// surrounding context (which matters for a context-sensitive byT5 model). The
// current sentence is highlighted; a sticky panel shows its model suggestion as
// an inline diff and the four actions. We still save ONE review per sentence.
//
// Keyboard-first: a = accept, e = edit, k = keep, f = flag (1/2/3 reason),
//   ← / → move between sentences, ⌘/Ctrl+Enter confirms an edit, Esc cancels.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  getDocumentSegments, submitReview,
  getRecombined, fetchExportJsonl, downloadText,
} from "../api/client";

const FLAG_REASONS = [
  { key: "1", value: "not-tibetan", label: "Not Tibetan" },
  { key: "2", value: "garbage", label: "Garbage / unreadable" },
  { key: "3", value: "unsure", label: "Unsure" },
];

// Char-level diff (LCS) of original vs suggestion, as runs of equal/del/ins.
function computeDiff(a, b) {
  if (a === b) return [{ type: "equal", text: a }];
  const n = a.length;
  const m = b.length;
  if (n * m > 250000) return [{ type: "del", text: a }, { type: "ins", text: b }];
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
      {parts.filter((p) => p.type !== "del").map((p, i) =>
        p.type === "ins" ? <ins key={i} className="diff-ins">{p.text}</ins> : <span key={i}>{p.text}</span>
      )}
    </span>
  );
}

function Original({ parts }) {
  return (
    <span className="tib">
      {parts.filter((p) => p.type !== "ins").map((p, i) =>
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

// What a sentence reads as in the flowing book text: the human's golden text
// once reviewed (so corrections show in context), else the original.
function displayText(seg) {
  if (seg.my_review && !seg.my_review.flagged) return seg.my_review.final_text;
  return seg.original_text;
}

function segClass(seg, isCurrent) {
  const parts = ["seg"];
  if (isCurrent) parts.push("current");
  if (seg.my_review) {
    if (seg.my_review.flagged) parts.push("flagged");
    else if (seg.my_review.action === "edit") parts.push("edited");
    else parts.push("reviewed");
  }
  return parts.join(" ");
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
  const currentRef = useRef(null);

  useEffect(() => {
    let alive = true;
    if (!docId) { setError("No document selected."); setSegments([]); return; }
    getDocumentSegments(docId)
      .then((data) => {
        if (!alive) return;
        setDoc(data.document);
        setSegments(data.segments);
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
    setSegments((segs) => segs.map((s) => (s.id === segmentId ? { ...s, my_review: review } : s)));
  }, []);

  const send = useCallback(async (payload, advance = true) => {
    if (!current || busy) return;
    setBusy(true);
    setError(null);
    try {
      const review = await submitReview(current.id, payload);
      applyReview(current.id, review);
      setMode("view");
      if (advance && idx < segments.length - 1) setIdx(idx + 1);
    } catch (e) {
      setError(e?.message || "Could not save your review.");
    } finally {
      setBusy(false);
    }
  }, [current, busy, idx, segments, applyReview]);

  const slug = (doc?.title || "document").replace(/[^\wༀ-࿿-]+/g, "_").slice(0, 60) || "document";

  const onExportText = useCallback(async () => {
    try {
      const data = await getRecombined(docId);
      downloadText(`${slug}.txt`, data.text);
    } catch (e) {
      setError(e?.message || "Could not build the corrected text.");
    }
  }, [docId, slug]);

  const onExportJsonl = useCallback(async () => {
    try {
      const text = await fetchExportJsonl(docId);
      if (!text.trim()) { setError("Nothing reviewed yet to export."); return; }
      downloadText(`${slug}.jsonl`, text, "application/x-ndjson");
    } catch (e) {
      setError(e?.message || "Could not export the reviewed data.");
    }
  }, [docId, slug]);

  const startEdit = useCallback(() => {
    if (!current) return;
    setEditText(current.my_review?.final_text ?? suggestion ?? current.original_text);
    setMode("edit");
  }, [current, suggestion]);

  useEffect(() => {
    if (mode === "edit" && editRef.current) { editRef.current.focus(); editRef.current.select(); }
  }, [mode]);

  // Keep the highlighted sentence in view as you navigate. (Guarded: jsdom and
  // some environments don't implement scrollIntoView.)
  useEffect(() => {
    const el = currentRef.current;
    if (el && typeof el.scrollIntoView === "function") {
      try { el.scrollIntoView({ block: "center", behavior: "smooth" }); } catch { /* no-op */ }
    }
  }, [idx]);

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
        case "ArrowRight": case "ArrowDown": e.preventDefault(); go(idx + 1); break;
        case "ArrowLeft": case "ArrowUp": e.preventDefault(); go(idx - 1); break;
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
  if (segments === null) return <main className="review-wrap"><div className="skeleton" /></main>;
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
    <main className="review-wrap book">
      <header className="review-top">
        <button className="btn ghost sm" onClick={() => navigate("/")}>← Home</button>
        <div className="review-doc-title">{doc?.title}</div>
        <div className="review-progress">Sentence {idx + 1} / {total} · {reviewedCount} reviewed</div>
        <div className="review-export">
          <button className="btn ghost sm" onClick={onExportText} title="Download the corrected document as text">
            ⤓ Corrected text
          </button>
          <button className="btn ghost sm" onClick={onExportJsonl} title="Download the reviewed data as JSONL training pairs">
            ⤓ JSONL
          </button>
        </div>
      </header>

      <div className="review-track">
        <div className="progress-fill" style={{ width: `${Math.round((reviewedCount / total) * 100)}%` }} />
      </div>

      {error && <div className="banner error" role="alert">{error}</div>}

      {/* The whole document, in reading order — context is always visible. */}
      <div className="book-pane">
        <p className="book-text tib">
          {segments.map((s, i) => (
            <span
              key={s.id}
              ref={i === idx ? currentRef : null}
              className={segClass(s, i === idx)}
              onClick={() => go(i)}
              title={s.my_review ? actionLabel(s.my_review) : "Not yet reviewed"}
            >
              {displayText(s)}
            </span>
          ))}
        </p>
      </div>

      {/* Sticky action panel for the current sentence. */}
      <section className="review-panel card">
        <div className="panel-head">
          <span className="seg-label">Model suggestion</span>
          {current.confidence != null && (
            <span className="confidence">{Math.round(current.confidence * 100)}% confident</span>
          )}
          {current.my_review && <span className="seg-answered">✓ {actionLabel(current.my_review)}</span>}
        </div>

        <div className="panel-diff seg-text">
          {hasChange ? (
            <>
              <Original parts={diff} />
              <span className="diff-arrow">→</span>
              <Suggestion parts={diff} />
            </>
          ) : (
            <span className="tib muted">No change suggested — the sentence is already clean.</span>
          )}
        </div>

        {mode === "edit" && (
          <div className="edit-box">
            <textarea ref={editRef} className="tib edit-area" rows={2}
              value={editText} onChange={(e) => setEditText(e.target.value)} />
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
            <div className="flag-prompt">Flag this sentence as…</div>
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

        {mode === "view" && (
          <div className="review-actions">
            <button className="btn primary" disabled={busy} onClick={() => send({ action: "accept" })}>
              <kbd>A</kbd> Accept
            </button>
            <button className="btn" disabled={busy} onClick={startEdit}><kbd>E</kbd> Edit</button>
            <button className="btn" disabled={busy} onClick={() => send({ action: "keep" })}>
              <kbd>K</kbd> Keep original
            </button>
            <button className="btn" disabled={busy} onClick={() => setMode("flag")}><kbd>F</kbd> Flag</button>
          </div>
        )}

        <nav className="review-nav">
          <button className="btn ghost sm" disabled={idx === 0} onClick={() => go(idx - 1)}>
            <kbd>←</kbd> Previous
          </button>
          <span className="legend">A accept · E edit · K keep · F flag · ← → move · click a sentence to jump</span>
          <button className="btn ghost sm" disabled={idx === total - 1} onClick={() => go(idx + 1)}>
            Next <kbd>→</kbd>
          </button>
        </nav>
      </section>
    </main>
  );
}
