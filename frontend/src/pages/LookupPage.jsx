import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import ErrorNotice from "../components/ErrorNotice.jsx";
import ExamCenterCard from "../components/ExamCenterCard.jsx";
import Header from "../components/Header.jsx";
import { DEMO_HINT } from "../demo.js";

function lookupMessage(error) {
  if (error.kind === "not_found" && /not published/i.test(error.message)) {
    return { tone: "warning", text: "Results aren't published yet. Check back later." };
  }
  if (error.kind === "not_found") {
    return { tone: "danger", text: "We couldn't find a student with that ID and name. Check both and try again." };
  }
  if (error.kind === "rate_limited") return { tone: "warning", text: "Too many tries. Wait a minute and try again." };
  return { tone: "danger", text: error.message };
}

export default function LookupPage() {
  const [studentId, setStudentId] = useState("");
  const [name, setName] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [message, setMessage] = useState(null);

  async function submit(event) {
    event.preventDefault();
    const errors = {};
    if (!studentId.trim()) errors.studentId = "Enter your student ID";
    if (!name.trim()) errors.name = "Enter your full name";
    setFieldErrors(errors);
    if (Object.keys(errors).length) return;

    setBusy(true);
    setResult(null);
    setMessage(null);
    try {
      setResult(await api.lookup(studentId.trim(), name.trim()));
    } catch (error) {
      setMessage(lookupMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page page-narrow">
      <Header />
      <h1>Find your exam center</h1>
      <p className="muted">Enter your student ID and your name exactly as registered.</p>
      {DEMO_HINT && <p className="muted">{DEMO_HINT}</p>}

      <form onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="student-id">Student ID</label>
          <input id="student-id" type="text" className="mono" autoComplete="off" value={studentId}
            onChange={(e) => { setStudentId(e.target.value); setFieldErrors((f) => ({ ...f, studentId: null })); }}
            aria-invalid={Boolean(fieldErrors.studentId)} aria-describedby="student-id-error" placeholder="S00001" />
          {fieldErrors.studentId && <div id="student-id-error" className="field-error">{fieldErrors.studentId}</div>}
        </div>
        <div className="field">
          <label htmlFor="student-name">Full name</label>
          <input id="student-name" type="text" autoComplete="name" value={name}
            onChange={(e) => { setName(e.target.value); setFieldErrors((f) => ({ ...f, name: null })); }}
            aria-invalid={Boolean(fieldErrors.name)} aria-describedby="student-name-error" />
          {fieldErrors.name && <div id="student-name-error" className="field-error">{fieldErrors.name}</div>}
        </div>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? "Searching…" : "Find my center"}
        </button>
      </form>

      <div aria-live="polite">
        {message && <ErrorNotice tone={message.tone}>{message.text}</ErrorNotice>}
        {result && <ExamCenterCard result={result} />}
      </div>

      <footer className="footer">
        Distances are straight-line estimates. Map data © OpenStreetMap contributors.{" "}
        <Link to="/admin/login">Admin login</Link>
      </footer>
    </main>
  );
}
