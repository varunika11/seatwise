import { useCallback, useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { clearToken, getToken } from "../auth.js";
import AllocationMap from "../components/AllocationMap.jsx";
import CityTable from "../components/CityTable.jsx";
import Comparison, { latestRuns } from "../components/Comparison.jsx";
import ErrorNotice from "../components/ErrorNotice.jsx";
import Header from "../components/Header.jsx";
import RunDetail from "../components/RunDetail.jsx";
import UploadCard from "../components/UploadCard.jsx";

// Default selection: the newest completed min-total run, else the newest run.
function defaultRunId(runs) {
  const latest = latestRuns(runs);
  if (latest.min_total && latest.min_total.status === "done") return latest.min_total.id;
  return runs.length ? runs[0].id : null;
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const [summary, setSummary] = useState(null);
  const [runs, setRuns] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState(null);

  const refresh = useCallback(async (select) => {
    try {
      const [s, r] = await Promise.all([api.summary(), api.runs()]);
      setSummary(s);
      setRuns(r);
      setLoadError(null);
      setSelectedId((current) => (select === "default" || !r.some((x) => x.id === current) ? defaultRunId(r) : current));
    } catch (e) {
      if (e.kind !== "unauthorized") setLoadError(e.message);
    }
  }, []);

  useEffect(() => {
    if (getToken()) refresh("default");
  }, [refresh]);

  if (!getToken()) return <Navigate to="/admin/login" replace />;

  async function runComparison() {
    setRunning(true);
    setRunError(null);
    try {
      await api.createRuns();
      await refresh("default");
    } catch (e) {
      setRunError(e.message);
    } finally {
      setRunning(false);
    }
  }

  function logout() {
    clearToken();
    navigate("/admin/login", { replace: true });
  }

  const hasData = summary && summary.total_students > 0 && summary.total_centers > 0;

  return (
    <main className="page">
      <Header home="/admin" onLogout={logout} />
      <h1>Exam center allocation</h1>
      {loadError && <ErrorNotice>{loadError}</ErrorNotice>}

      <section className="section" aria-labelledby="dataset-heading">
        <div className="section-head"><h2 id="dataset-heading">Dataset</h2></div>
        <div className="grid-2">
          <UploadCard kind="centers" summary={summary} onUploaded={() => refresh("default")} />
          <UploadCard kind="students" summary={summary} onUploaded={() => refresh("default")} />
        </div>
      </section>

      <section className="section" aria-labelledby="cities-heading">
        <div className="section-head"><h2 id="cities-heading">Cities</h2></div>
        {summary ? <CityTable summary={summary} /> : <p className="muted">Loading…</p>}
      </section>

      <section className="section" aria-labelledby="compare-heading">
        <div className="section-head">
          <h2 id="compare-heading">Strategy comparison</h2>
          <button type="button" className="btn btn-primary" onClick={runComparison} disabled={running || !hasData}>
            {running ? "Running…" : "Run comparison"}
          </button>
        </div>
        {runError && <ErrorNotice>{runError}</ErrorNotice>}
        {!hasData && <p className="muted">Upload centers and students to start.</p>}
        {hasData && runs.length === 0 && <p className="muted">Run the comparison to see how the strategies compare.</p>}
        {runs.length > 0 && <Comparison runs={runs} selectedId={selectedId} onSelect={setSelectedId} />}
      </section>

      {selectedId && (
        <section className="section" aria-labelledby="detail-heading">
          <div className="section-head"><h2 id="detail-heading">Run details</h2></div>
          <RunDetail runId={selectedId} onPublished={() => refresh()} />
        </section>
      )}

      {selectedId && (
        <section className="section" aria-labelledby="map-heading">
          <div className="section-head"><h2 id="map-heading">Map</h2></div>
          <AllocationMap runId={selectedId} />
        </section>
      )}

      <footer className="footer">
        Distances are straight-line (haversine) estimates. Map data © OpenStreetMap contributors · Geocoding: Nominatim.
      </footer>
    </main>
  );
}
