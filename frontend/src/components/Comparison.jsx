import { useState } from "react";
import { STRATEGIES, formatKm } from "../strategies.js";
import ErrorNotice from "./ErrorNotice.jsx";

const METRICS = [
  { key: "total_km", label: "Total", digits: 0 },
  { key: "avg_km", label: "Average", digits: 2 },
  { key: "max_km", label: "Longest trip", digits: 1 },
];

// The newest run of each strategy (the API lists runs newest first).
export function latestRuns(runs) {
  const latest = {};
  for (const run of runs) if (!latest[run.strategy]) latest[run.strategy] = run;
  return latest;
}

export default function Comparison({ runs, selectedId, onSelect }) {
  const [metric, setMetric] = useState("total_km");
  const latest = latestRuns(runs);
  const done = STRATEGIES.map((s) => latest[s.key]).filter((r) => r && r.status === "done");
  const best = latest.min_total && latest.min_total.status === "done" ? latest.min_total : null;
  // Totals are only comparable when every strategy placed every student.
  const comparable = best && done.length === STRATEGIES.length && done.every((r) => r.all_feasible);
  const maxValue = Math.max(...done.map((r) => r[metric] || 0), 0);
  const m = METRICS.find((x) => x.key === metric);

  return (
    <div>
      <div className="segmented" role="group" aria-label="Compare by">
        {METRICS.map((x) => (
          <button key={x.key} type="button" aria-pressed={metric === x.key} onClick={() => setMetric(x.key)}>
            {x.label}
          </button>
        ))}
      </div>

      <div className="bars" aria-label={`${m.label} distance by strategy`}>
        {STRATEGIES.map((s) => {
          const run = latest[s.key];
          if (!run) return null;
          if (run.status !== "done") {
            return (
              <div className="bar-row" key={s.key}>
                <span className="bar-label">{s.name}</span>
                <span><span className="badge badge-danger"><span aria-hidden="true">✕ </span>Failed</span>{" "}
                  <span className="small muted">{run.error}</span></span>
                <span />
              </div>
            );
          }
          const value = run[metric];
          const width = maxValue > 0 && value !== null ? `${(value / maxValue) * 100}%` : "0";
          return (
            <div className="bar-row" key={s.key}>
              <span className="bar-label">{s.name} <span className="small muted">· {s.note}</span></span>
              <div className="bar-track"><div className="bar" style={{ width, background: s.bar }} /></div>
              <span className={`bar-value${s.key === "min_total" ? " best" : ""}`}>{formatKm(value, m.digits)}</span>
            </div>
          );
        })}
      </div>

      {!comparable && done.length > 0 && done.some((r) => r.all_feasible === false) && (
        <ErrorNotice tone="warning">
          Seats are short, so each strategy leaves out different students. Totals are not directly comparable.
        </ErrorNotice>
      )}

      <div className="table-wrap" style={{ marginTop: 12 }}>
        <table>
          <thead>
            <tr>
              <th>Strategy</th><th className="num">Assigned</th><th className="num">Unassigned</th>
              <th className="num">Total</th><th className="num">Average</th><th className="num">Longest</th>
              {comparable && <th className="num">vs optimal</th>}
              <th className="num">Runtime</th>
            </tr>
          </thead>
          <tbody>
            {STRATEGIES.map((s) => {
              const run = latest[s.key];
              if (!run) return null;
              const ok = run.status === "done";
              const vs = comparable && ok ? run.total_km / best.total_km - 1 : null;
              return (
                <tr key={s.key} className={run.id === selectedId ? "selected" : ""}>
                  <td>
                    <button type="button" className="btn-link" onClick={() => onSelect(run.id)}
                      aria-current={run.id === selectedId ? "true" : undefined}>
                      {s.name}
                    </button>
                    {run.is_published && <> <span className="stamp">Published</span></>}
                  </td>
                  <td className="num">{ok ? run.assigned : "–"}</td>
                  <td className="num">{ok ? run.unassigned : "–"}</td>
                  <td className="num">{ok ? formatKm(run.total_km, 0) : "–"}</td>
                  <td className="num">{ok ? formatKm(run.avg_km, 2) : "–"}</td>
                  <td className="num">{ok ? formatKm(run.max_km, 1) : "–"}</td>
                  {comparable && <td className="num">{vs === null ? "–" : `+${(vs * 100).toFixed(1)}%`}</td>}
                  <td className="num">{ok && run.runtime_ms !== null ? `${run.runtime_ms.toFixed(1)} ms` : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="small muted" style={{ marginTop: 8 }}>Select a strategy to see its details below.</p>
    </div>
  );
}
