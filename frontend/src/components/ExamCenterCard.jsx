import { REASONS, formatKm } from "../strategies.js";
import CenterMap from "./CenterMap.jsx";

// The student's allocation result. Deliberately not called a "hall ticket" or
// "admit card": it's a lookup result, not the official exam document.
export default function ExamCenterCard({ result }) {
  const assigned = result.status === "assigned" && result.center;
  return (
    <article className="ticket" aria-label="Your exam center">
      <div className="ticket-top">
        <span className="mono small muted">Your exam center · {result.student_id}</span>
        {assigned && <span className="stamp">Published</span>}
      </div>
      <div className="ticket-body">
        <div className="small muted">{result.name} · {result.city}</div>
        {assigned ? (
          <>
            <h2 className="ticket-center">{result.center.name}</h2>
            <div className="small muted">{result.center.address}</div>
            <div className="mono small muted">Center code {result.center.code}</div>
          </>
        ) : (
          <>
            <h2 className="ticket-center">No center assigned</h2>
            <p className="small">
              {REASONS[result.reason] || "No center could be assigned."} Please contact the exam office.
            </p>
          </>
        )}
      </div>
      {assigned && (
        <>
          <div className="ticket-perf" />
          <div className="ticket-foot">
            <span className="muted">Straight-line distance</span>
            <span className="mono" style={{ color: "var(--accent-text)" }}>{formatKm(result.distance_km)}</span>
          </div>
          <CenterMap lat={result.center.lat} lng={result.center.lng} label={result.center.name} />
        </>
      )}
    </article>
  );
}
