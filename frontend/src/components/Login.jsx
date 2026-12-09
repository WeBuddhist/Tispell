// Login screen. Working component for TICKET 08.
// - Auth0 mode: a button that hands off to the backend's server-side /login.
// - Dev mode: a form to pick which identity the backend should treat you as
//   (sent as the X-Dev-User-Email header on every request).
import { useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

export default function Login() {
  const { auth0Enabled, loginDev, loginAuth0, loading, error } = useAuth();
  const [email, setEmail] = useState("dev@local");
  const navigate = useNavigate();
  const location = useLocation();
  const from = location.state?.from?.pathname || "/";

  const onSubmit = async (e) => {
    e.preventDefault();
    if (!email.trim()) return;
    await loginDev(email);
    navigate(from, { replace: true });
  };

  return (
    <main style={{ maxWidth: 420, margin: "4rem auto", fontFamily: "system-ui, sans-serif" }}>
      <h1>TiSpell</h1>
      <p>Tibetan spell-check review platform</p>
      {error && <p style={{ color: "crimson" }}>Backend unreachable: {error}</p>}

      {auth0Enabled ? (
        <button onClick={loginAuth0} disabled={loading}>
          Log in with Auth0
        </button>
      ) : (
        <form onSubmit={onSubmit}>
          <label htmlFor="dev-email">Dev login — sign in as:</label>
          <br />
          <input
            id="dev-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            style={{ width: "100%", padding: "0.5rem", margin: "0.5rem 0" }}
          />
          <button type="submit" disabled={loading}>
            Continue
          </button>
          <p style={{ fontSize: "0.85rem", color: "#666" }}>
            Auth0 is not configured, so the backend runs its dev-login fallback.
            Emails in <code>TISPELL_ADMIN_EMAILS</code> get the admin role.
          </p>
        </form>
      )}
    </main>
  );
}
