// Auth state for the whole app, built entirely on the backend's identity seam
// (tispell.app.get_current_user). There is NO SPA Auth0 integration: we ask the
// backend who we are via GET /api/me and defer login/logout to its server-side
// routes.
//
// Two modes, decided by the backend and surfaced on /api/me as `auth0_enabled`:
//   * Auth0 mode  — the session cookie identifies the user; a 401 means
//                   anonymous, and login navigates to the backend's /login.
//   * Dev mode    — the backend reads identity from the X-Dev-User-Email header.
//                   "Logging in" = choosing an email (stored locally and sent on
//                   every request). Anonymous = no email chosen yet.
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getMe, getDevEmail, setDevEmail, loginUrl, logoutUrl } from "../api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null); // null = anonymous
  const [auth0Enabled, setAuth0Enabled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Resolve identity from the backend on mount (and on demand).
  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getMe();
      if (res.ok) {
        setAuth0Enabled(!!res.user.auth0_enabled);
        if (res.user.auth0_enabled) {
          // Signed in via the session cookie.
          setUser(res.user);
        } else {
          // Dev mode: only "logged in" once an identity has been chosen.
          setUser(getDevEmail() ? res.user : null);
        }
      } else {
        // 401 (or other) — not signed in. Auth0 mode is implied by a 401.
        if (res.status === 401) setAuth0Enabled(true);
        setUser(null);
      }
    } catch (e) {
      setError(e?.message || "Could not reach the backend");
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  // Dev-mode login: remember the chosen email, then fetch identity+role.
  const loginDev = async (email) => {
    setDevEmail(email.trim());
    await refresh();
  };

  // Auth0-mode login: hand the browser to the backend's server-side route.
  const loginAuth0 = () => {
    window.location.assign(loginUrl());
  };

  const logout = () => {
    if (auth0Enabled) {
      window.location.assign(logoutUrl());
      return;
    }
    setDevEmail(null);
    setUser(null);
  };

  const value = {
    user,
    auth0Enabled,
    loading,
    error,
    isAuthenticated: !!user,
    refresh,
    loginDev,
    loginAuth0,
    logout,
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
