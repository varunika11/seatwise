import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { setToken } from "../auth.js";
import ErrorNotice from "../components/ErrorNotice.jsx";
import Header from "../components/Header.jsx";

export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function submit(event) {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Enter your username and password");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { access_token: token } = await api.login(username.trim(), password);
      setToken(token);
      navigate("/admin", { replace: true });
    } catch (e) {
      if (e.kind === "unauthorized") setError("Wrong username or password");
      else if (e.kind === "rate_limited") setError("Too many failed attempts. Try again in 15 minutes.");
      else setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page page-narrow">
      <Header />
      <h1>Admin login</h1>
      {location.state?.message && <ErrorNotice tone="warning">{location.state.message}</ErrorNotice>}
      <form onSubmit={submit} noValidate className="card" style={{ marginTop: 16 }}>
        <div className="field">
          <label htmlFor="username">Username</label>
          <input id="username" type="text" autoComplete="username" value={username}
            onChange={(e) => setUsername(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </div>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? "Logging in…" : "Log in"}
        </button>
      </form>

      <footer className="footer">
        Looking for your exam center? <Link to="/">Student lookup</Link>
      </footer>
    </main>
  );
}
