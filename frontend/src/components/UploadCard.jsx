import { useRef, useState } from "react";
import { api } from "../api.js";
import ErrorNotice from "./ErrorNotice.jsx";

const TITLES = { centers: "Exam centers", students: "Students" };
const COLUMNS = {
  centers: "center_code, name, city, address, capacity, lat, lng",
  students: "student_id, name, city, address, lat, lng",
};

function warningText(kind, summary) {
  const count = kind === "centers" ? summary.total_centers : summary.total_students;
  const runs = summary.runs;
  const published = summary.published_run_id ? ", including the published one" : "";
  return `Uploading ${kind} replaces all ${count} ${kind} and deletes ${runs} existing run${runs === 1 ? "" : "s"}${published}. Continue?`;
}

export default function UploadCard({ kind, summary, onUploaded }) {
  const inputRef = useRef(null);
  const dialogRef = useRef(null);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);

  async function upload() {
    setBusy(true);
    setReport(null);
    setError(null);
    try {
      setReport(await api.upload(kind, file));
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
      onUploaded();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    if (!file) {
      setError({ kind: "client", message: "Choose a CSV file first" });
      return;
    }
    if (summary && summary.runs > 0) {
      dialogRef.current.showModal(); // uploading deletes runs: confirm first
      return;
    }
    upload();
  }

  return (
    <form className="card" onSubmit={submit}>
      <h3>{TITLES[kind]}</h3>
      <p className="small muted" style={{ marginTop: 4 }}>
        CSV columns: <span className="mono">{COLUMNS[kind]}</span>. Rows without lat/lng are looked up by address.
      </p>
      <div className="field">
        <label htmlFor={`file-${kind}`}>CSV file</label>
        <input id={`file-${kind}`} ref={inputRef} type="file" accept=".csv,text/csv"
          onChange={(e) => { setFile(e.target.files[0] || null); setError(null); }} />
      </div>
      <button type="submit" className="btn" disabled={busy}>{busy ? "Uploading…" : `Upload ${kind}`}</button>

      {report && (
        <ErrorNotice tone="success">
          Imported <span className="mono">{report.imported}</span> of <span className="mono">{report.total_rows}</span> rows.
          {report.geocoded + report.cache_hits > 0 && (
            <> Addresses looked up: <span className="mono">{report.geocoded}</span>, from cache:{" "}
              <span className="mono">{report.cache_hits}</span>. Geocoding: Nominatim / OpenStreetMap.</>
          )}
        </ErrorNotice>
      )}
      {error && error.kind === "report" && (
        <>
          <ErrorNotice>File rejected. Nothing was imported. Fix the rows below and upload again.</ErrorNotice>
          <div className="table-wrap">
            <table>
              <thead><tr><th className="num">Row</th><th>Column</th><th>Problem</th></tr></thead>
              <tbody>
                {error.data.errors.map((e, i) => (
                  <tr key={i}>
                    <td className="num">{e.row ?? "file"}</td>
                    <td className="mono">{e.column ?? "–"}</td>
                    <td>{e.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {error && error.kind === "too_large" && (
        <ErrorNotice>{error.message.charAt(0).toUpperCase() + error.message.slice(1)}. Nothing was imported.</ErrorNotice>
      )}
      {error && !["report", "too_large"].includes(error.kind) && <ErrorNotice>{error.message}</ErrorNotice>}

      <dialog ref={dialogRef} aria-labelledby={`confirm-${kind}`}>
        <h3 id={`confirm-${kind}`}>Replace {kind}?</h3>
        {summary && <p style={{ marginTop: 8 }}>{warningText(kind, summary)}</p>}
        <div className="btn-row">
          <button type="button" className="btn" onClick={() => { dialogRef.current.close(); upload(); }}>
            Replace and delete runs
          </button>
          <button type="button" className="btn" onClick={() => dialogRef.current.close()} autoFocus>Cancel</button>
        </div>
      </dialog>
    </form>
  );
}
