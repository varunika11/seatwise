import { useEffect, useState } from "react";
import { api } from "../api.js";
import { REASONS, strategyName } from "../strategies.js";
import ErrorNotice from "./ErrorNotice.jsx";

const UNASSIGNED_SHOWN = 100;

export default function RunDetail({ runId, onPublished }) {
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // "publish" | "export" | null
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setRun(null);
    setError(null);
    setNotice(null);
    api.run(runId).then((r) => !cancelled && setRun(r)).catch((e) => !cancelled && setError(e.message));
    return () => { cancelled = true; };
  }, [runId]);

  async function publish() {
    setBusy("publish");
    setNotice(null);
    try {
      setRun({ ...run, ...(await api.publish(runId)) });
      setNotice({ tone: "success", text: "Published. Students can now look up their centers from this run." });
      onPublished();
    } catch (e) {
      setNotice({ tone: "danger", text: e.message });
    } finally {
      setBusy(null);
    }
  }

  async function exportCsv() {
    setBusy("export");
    setNotice(null);
    try {
      const filename = await api.exportCsv(runId);
      setNotice({ tone: "success", text: `Downloaded ${filename}` });
    } catch (e) {
      setNotice({ tone: "danger", text: e.message });
    } finally {
      setBusy(null);
    }
  }

  if (error) return <ErrorNotice>{error}</ErrorNotice>;
  if (!run) return <p className="muted">Loading run…</p>;

  const loads = [...run.per_center_load].sort((a, b) => a.city.localeCompare(b.city) || a.center_code.localeCompare(b.center_code));
  const unassigned = run.unassigned_students;

  return (
    <div>
      <div className="btn-row" style={{ marginBottom: 12 }}>
        <span className="mono small muted">Run {run.id} · {strategyName(run.strategy)} · seed {run.seed}</span>
        {run.is_published ? (
          <span className="stamp">Published</span>
        ) : (
          run.status === "done" && (
            <button type="button" className="btn" onClick={publish} disabled={busy !== null}>
              {busy === "publish" ? "Publishing…" : "Publish this run"}
            </button>
          )
        )}
        {run.status === "done" && (
          <button type="button" className="btn" onClick={exportCsv} disabled={busy !== null}>
            {busy === "export" ? "Preparing…" : "Export CSV"}
          </button>
        )}
      </div>
      {notice && <ErrorNotice tone={notice.tone}>{notice.text}</ErrorNotice>}
      {run.status !== "done" && <ErrorNotice>This run failed: {run.error}</ErrorNotice>}

      {run.status === "done" && (
        <div className="grid-2">
          <div className="card">
            <h3>Center load</h3>
            <p className="small muted" style={{ marginTop: 4 }}>Assigned students out of seats.</p>
            {loads.map((c) => {
              const full = c.assigned >= c.capacity;
              return (
                <div className="load-row" key={c.center_code}>
                  <span className="mono" title={`${c.center_name}, ${c.city}`}>{c.center_code}</span>
                  <div className="load-track" aria-hidden="true">
                    <div className={`load-fill${full ? " full" : ""}`} style={{ width: `${Math.min(100, (c.assigned / c.capacity) * 100)}%` }} />
                  </div>
                  <span className="mono" style={{ textAlign: "right" }}>
                    {c.assigned}/{c.capacity}{full && <span className="muted"> full</span>}
                  </span>
                </div>
              );
            })}
          </div>
          <div className="card">
            <h3>Unassigned students</h3>
            {unassigned.length === 0 ? (
              <p className="small muted" style={{ marginTop: 4 }}>Every student has a center in this run.</p>
            ) : (
              <>
                <p className="small muted" style={{ marginTop: 4 }}>
                  <span className="mono">{unassigned.length}</span> students without a center.
                  {unassigned.length > UNASSIGNED_SHOWN && ` Showing the first ${UNASSIGNED_SHOWN}; the CSV export has all of them.`}
                </p>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Student</th><th>City</th><th>Reason</th></tr></thead>
                    <tbody>
                      {unassigned.slice(0, UNASSIGNED_SHOWN).map((s) => (
                        <tr key={s.student_id}>
                          <td><span className="mono">{s.student_id}</span> <span className="small muted">{s.name}</span></td>
                          <td>{s.city}</td>
                          <td className="small">{REASONS[s.reason] || s.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
