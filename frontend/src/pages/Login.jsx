import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";

export default function Login({ onLogin }) {
  const [username, setUsername] = useState("drsmith");
  const [password, setPassword] = useState("demo123");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      const clin = await api.login(username, password);
      onLogin(clin);
      nav("/");
    } catch (e) {
      setErr("Invalid credentials");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-shell">
      <form className="login-card" onSubmit={submit}>
        <div className="login-logo">⚕</div>
        <h1>Clinician Sign In</h1>
        <p className="muted">Interoperability Platform Demo</p>

        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {err && <div className="error">{err}</div>}
        <button type="submit" disabled={busy} className="btn-primary">
          {busy ? "Signing in…" : "Sign In"}
        </button>
        <div className="hint">
          Demo users: <code>drsmith</code> or <code>drjones</code> &middot; password <code>demo123</code>
        </div>
      </form>
    </div>
  );
}
