// Home: shows who you are (the working identity display for TICKET 08) and links
// to the stubbed screens. The pool/personalized homepage is a LATER ticket.
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

export default function Home() {
  const { user, logout } = useAuth();

  return (
    <main style={{ maxWidth: 640, margin: "3rem auto", fontFamily: "system-ui, sans-serif" }}>
      <h1>TiSpell</h1>

      <section
        aria-label="current-user"
        style={{ border: "1px solid #ddd", borderRadius: 8, padding: "1rem", margin: "1rem 0" }}
      >
        <h2 style={{ marginTop: 0 }}>Signed in</h2>
        <p data-testid="me-email">
          <strong>Email:</strong> {user.email}
        </p>
        <p data-testid="me-role">
          <strong>Role:</strong> {user.role}
          {user.is_admin ? " (admin)" : ""}
        </p>
        <p style={{ fontSize: "0.85rem", color: "#666" }}>
          user #{user.id} · reliability {String(user.reliability_score)} ·
          {user.auth0_enabled ? " Auth0" : " dev-login"}
        </p>
        <button onClick={logout}>Log out</button>
      </section>

      <nav>
        <ul>
          <li><Link to="/review">Review screen</Link> (stub — later ticket)</li>
          {user.is_admin && <li><Link to="/admin">Admin panel</Link> (stub — later ticket)</li>}
        </ul>
      </nav>
    </main>
  );
}
