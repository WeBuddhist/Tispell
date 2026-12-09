// Shared API client. Every component talks to the backend through this module
// so the fetch details (base URL, credentials, dev-identity header) live in one
// place. TICKET 08 only exercises getMe(); the rest are the seams later tickets
// fill in.
//
// Requests are same-origin by default: the Vite dev server (see vite.config.js)
// proxies /api, /login, /logout and /callback to the FastAPI backend, so the
// browser never makes a cross-origin request and the Auth0 session cookie is
// sent automatically. Set VITE_API_BASE to point at a backend on another origin
// (CORS + cookie config then become your responsibility).

const API_BASE = import.meta.env.VITE_API_BASE || "";

// Dev-login fallback: when Auth0 is NOT configured, the backend reads identity
// from the X-Dev-User-Email header (tispell.auth.DEV_USER_HEADER). We persist
// the chosen email so a reload keeps you "logged in" as that identity.
const DEV_EMAIL_KEY = "tispell_dev_email";
const DEV_USER_HEADER = "X-Dev-User-Email";

export function getDevEmail() {
  try {
    return localStorage.getItem(DEV_EMAIL_KEY) || null;
  } catch {
    return null;
  }
}

export function setDevEmail(email) {
  try {
    if (email) localStorage.setItem(DEV_EMAIL_KEY, email);
    else localStorage.removeItem(DEV_EMAIL_KEY);
  } catch {
    /* storage unavailable (private mode) — identity just won't persist */
  }
}

function devHeaders() {
  const email = getDevEmail();
  return email ? { [DEV_USER_HEADER]: email } : {};
}

/**
 * GET /api/me — the current user and role.
 * Resolves to { ok: true, user } on 200, { ok: false, status } otherwise
 * (401 = anonymous in Auth0 mode). Never throws on an auth failure; only a
 * network/transport error rejects.
 */
export async function getMe() {
  const res = await fetch(`${API_BASE}/api/me`, {
    method: "GET",
    credentials: "include",
    headers: { Accept: "application/json", ...devHeaders() },
  });
  if (!res.ok) return { ok: false, status: res.status };
  return { ok: true, user: await res.json() };
}

// Server-side auth entry points. In Auth0 mode these are the backend's own
// routes (a later ticket wires /login and /callback); we just hand the browser
// over so the whole OAuth dance stays server-side — no SPA Auth0 SDK.
export function loginUrl() {
  return `${API_BASE}/login`;
}
export function logoutUrl() {
  return `${API_BASE}/logout`;
}
