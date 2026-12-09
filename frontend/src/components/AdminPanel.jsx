// AdminPanel — STUB. Book upload, user management and export land in a later
// ticket. Routing already gates it to admins (see App.jsx).
import { Link } from "react-router-dom";

export default function AdminPanel() {
  return (
    <main style={{ maxWidth: 640, margin: "3rem auto", fontFamily: "system-ui, sans-serif" }}>
      <h1>Admin</h1>
      <p>Placeholder. Upload, user management and export land in a later ticket.</p>
      <Link to="/">← Home</Link>
    </main>
  );
}
