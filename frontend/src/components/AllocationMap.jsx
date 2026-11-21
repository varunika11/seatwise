import { useEffect, useMemo, useState } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, useMap } from "react-leaflet";
import { api } from "../api.js";
import { LINE_CAP, cityKey, linesFor } from "../mapLines.js";
import useThemeTokens from "../useThemeTokens.js";
import ErrorNotice from "./ErrorNotice.jsx";

// Re-frame the map whenever the set of points to show changes.
function FitBounds({ points }) {
  const map = useMap();
  useEffect(() => {
    if (points.length) map.fitBounds(points, { padding: [24, 24], maxZoom: 14 });
  }, [map, points]);
  return null;
}

function Swatch({ children }) {
  return <svg width="16" height="14" aria-hidden="true" style={{ verticalAlign: "-2px", marginRight: 4 }}>{children}</svg>;
}

export default function AllocationMap({ runId }) {
  const t = useThemeTokens(["ink", "accent", "bar-greedy", "danger", "field-border"]);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [city, setCity] = useState("");
  const [showLines, setShowLines] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError(null);
    Promise.all([api.centers(), api.students(), api.allocations(runId)])
      .then(([centers, students, pairs]) => !cancelled && setData({ centers, students, pairs }))
      .catch((e) => !cancelled && setError(e.message));
    return () => { cancelled = true; };
  }, [runId]);

  const view = useMemo(() => {
    if (!data) return null;
    const studentCity = Object.fromEntries(data.students.map((s) => [s.student_id, s.city]));
    const assigned = new Set(data.pairs.map((p) => p.student_id));
    const cities = new Map(); // key -> display name
    for (const row of [...data.centers, ...data.students]) {
      if (!cities.has(cityKey(row.city))) cities.set(cityKey(row.city), row.city);
    }
    const inView = (row) => !city || cityKey(row.city) === city;
    const centers = data.centers.filter(inView);
    const students = data.students.filter(inView);
    const points = [...centers, ...students].map((r) => [r.lat, r.lng]);
    return {
      cities: [...cities.entries()].sort((a, b) => a[1].localeCompare(b[1])),
      centers,
      students,
      assigned,
      points,
      unassigned: data.students.length - assigned.size,
      ...linesFor(city, data.pairs, studentCity),
    };
  }, [data, city]);

  if (error) return <ErrorNotice>{error}</ErrorNotice>;
  if (!view) return <p className="muted">Loading map…</p>;

  const summary = `Map of run ${runId}: ${data.centers.length} centers, ${data.students.length} students, ${view.unassigned} unassigned`;

  return (
    <div>
      <div className="map-controls">
        <label htmlFor="map-city" className="inline-label">City</label>
        <select id="map-city" value={city} onChange={(e) => setCity(e.target.value)} style={{ width: "auto" }}>
          <option value="">All cities (no lines)</option>
          {view.cities.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
        <label className="checkbox">
          <input type="checkbox" checked={showLines} disabled={!city} onChange={(e) => setShowLines(e.target.checked)} />
          Show lines
        </label>
        {city && showLines && (
          <span className="small muted">
            {view.total > LINE_CAP
              ? `Showing lines for ${LINE_CAP} of ${view.total} assigned students`
              : `Showing lines for ${view.total} assigned students`}
          </span>
        )}
      </div>

      <div className="map-box map-box-lg" role="img" aria-label={summary}>
        <MapContainer center={[22.5, 79]} zoom={5} preferCanvas style={{ height: "100%", width: "100%" }}>
          <TileLayer
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · Geocoding: Nominatim'
            maxZoom={19}
          />
          <FitBounds points={view.points} />
          {showLines && view.lines.map((p) => (
            <Polyline key={`l-${p.student_id}`} positions={[[p.student_lat, p.student_lng], [p.center_lat, p.center_lng]]}
              pathOptions={{ color: t["field-border"], weight: 1, opacity: 0.9 }} />
          ))}
          {view.students.map((s) => (
            view.assigned.has(s.student_id) ? (
              <CircleMarker key={s.student_id} center={[s.lat, s.lng]} radius={3}
                pathOptions={{ stroke: false, fillColor: t["bar-greedy"], fillOpacity: 0.9 }} />
            ) : (
              <CircleMarker key={s.student_id} center={[s.lat, s.lng]} radius={4}
                pathOptions={{ color: t.danger, weight: 1.5, fill: false }} />
            )
          ))}
          {view.centers.map((c) => (
            <CircleMarker key={c.center_code} center={[c.lat, c.lng]} radius={8}
              pathOptions={{ color: t.ink, weight: 2, fillColor: t.accent, fillOpacity: 0.95 }} />
          ))}
        </MapContainer>
      </div>

      <div className="legend small muted">
        <span><Swatch><circle cx="8" cy="7" r="5.5" fill={t.accent} stroke={t.ink} strokeWidth="1.5" /></Swatch>Exam center</span>
        <span><Swatch><circle cx="8" cy="7" r="3.5" fill={t["bar-greedy"]} /></Swatch>Student</span>
        <span><Swatch><circle cx="8" cy="7" r="3.5" fill="none" stroke={t.danger} strokeWidth="1.5" /></Swatch>Unassigned student</span>
        <span><Swatch><line x1="0" y1="7" x2="16" y2="7" stroke={t["field-border"]} /></Swatch>Student to assigned center</span>
      </div>
    </div>
  );
}
