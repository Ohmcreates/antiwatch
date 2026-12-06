import { useEffect, useState } from "react";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export function SatelliteVerificationPage() {
  const [projectId, setProjectId] = useState("ODRRP-2026-014");
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [timeline, setTimeline] = useState<Record<string, unknown> | null>(null);
  const [compare, setCompare] = useState<Record<string, unknown> | null>(null);
  const [status, setStatus] = useState("");
  const token = localStorage.getItem("pw_token") ?? "";

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/egov/satellite/health`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then(setHealth)
      .catch(() => setHealth(null));
  }, [token]);

  const loadTimeline = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setStatus("Loading satellite & photo timeline...");
    try {
      const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
      const [tlRes, cmpRes] = await Promise.all([
        fetch(`${API_BASE}/egov/projects/${encodeURIComponent(projectId)}/verification-timeline`, { headers }),
        fetch(`${API_BASE}/egov/projects/${encodeURIComponent(projectId)}/satellite/compare`, { headers }),
      ]);
      if (!tlRes.ok) {
        const err = await tlRes.json().catch(() => ({}));
        setStatus(err.detail ?? "Sign in to view project verification timeline.");
        return;
      }
      setTimeline(await tlRes.json());
      if (cmpRes.ok) {
        setCompare(await cmpRes.json());
      }
      setStatus("");
    } catch {
      setStatus("API offline");
    }
  };

  const fetchLatestSatellite = async () => {
    if (!token) {
      setStatus("Sign in as Government Officer, Auditor, or Admin to fetch live GEE imagery.");
      return;
    }
    setStatus("Querying Google Earth Engine...");
    const res = await fetch(`${API_BASE}/egov/projects/${encodeURIComponent(projectId)}/satellite/fetch-latest`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setStatus(body.detail ?? "Live satellite fetch unavailable.");
      return;
    }
    setStatus(`Satellite status: ${body.status}${body.scene_id ? ` (${body.scene_id})` : ""}`);
    await loadTimeline();
  };

  const baseline = timeline?.baseline_scene as Record<string, unknown> | null | undefined;
  const latest = timeline?.latest_scene as Record<string, unknown> | null | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[#e4e2da] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            Remote Sensing &amp; Geo-Verification
          </p>
          <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
            Satellite &amp; Site Photo Verification
          </h1>
          <p className="mt-1.5 text-sm text-[#475569]">
            Live Google Earth Engine (Sentinel-2) integration, historical scene preservation, and geotagged photo timeline.
          </p>
        </div>
        {health && (
          <span className="rounded-full border border-[#40A982]/40 bg-[#40A982]/12 px-3 py-1 text-xs font-semibold text-[#1f6f52]">
            GEE Provider: {String(health.status)}
          </span>
        )}
      </div>

      <form onSubmit={loadTimeline} className="dossier-card p-4 flex flex-wrap gap-3 items-end">
        <div className="flex-1 min-w-[220px]">
          <label htmlFor="sat-project-id" className="block text-xs font-semibold text-[#57534e] mb-1">
            Project ID
          </label>
          <input
            id="sat-project-id"
            type="text"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
          />
        </div>
        <button type="submit" className="rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white">
          Load Verification Timeline
        </button>
        <button type="button" onClick={fetchLatestSatellite} className="rounded-lg border border-[#141413] bg-white px-4 py-2 text-xs font-semibold text-[#141413]">
          FETCH LATEST SATELLITE IMAGERY
        </button>
      </form>
      {status && <p className="text-xs text-[#57534e]">{status}</p>}

      {timeline && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="dossier-card p-4 space-y-1">
              <p className="text-xs font-bold uppercase text-[#57534e]">Satellite Baseline</p>
              {baseline ? (
                <div className="text-xs space-y-1">
                  <p className="font-semibold">{String(baseline.provider)} · {String(baseline.acquisition_date)}</p>
                  <p>Scene: {String(baseline.scene_id)} · Resolution: {String(baseline.resolution_m)}m · Cloud: {String(baseline.cloud_cover_pct)}%</p>
                  {Boolean(baseline.is_synthetic_fixture) ? (
                    <span className="inline-block rounded bg-amber-100 px-2 py-0.5 text-[11px] font-medium">Mock / Synthetic Fixture</span>
                  ) : (
                    <span className="inline-block rounded bg-emerald-100 text-emerald-800 px-2 py-0.5 text-[11px] font-medium">Stored Real Satellite Imagery</span>
                  )}
                </div>
              ) : (
                <p className="text-xs font-semibold text-amber-700">{String(timeline.baseline_status)}</p>
              )}
            </div>
            <div className="dossier-card p-4 space-y-1">
              <p className="text-xs font-bold uppercase text-[#57534e]">Latest Satellite Scene</p>
              {latest ? (
                <div className="text-xs space-y-1">
                  <p className="font-semibold">{String(latest.provider)} · {String(latest.acquisition_date)}</p>
                  <p>Scene: {String(latest.scene_id)} · Change: {String(latest.change_detected)} · {String(latest.change_summary ?? "No summary")}</p>
                </div>
              ) : (
                <p className="text-xs text-[#57534e]">No subsequent scene registered.</p>
              )}
            </div>
          </div>

          {compare && (
            <div className="dossier-card p-4 space-y-1 text-xs">
              <p className="font-bold uppercase text-[#57534e]">Before / After Change Detection</p>
              <pre className="bg-stone-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify(compare, null, 2)}</pre>
            </div>
          )}

          <div className="dossier-card p-4 space-y-2">
            <h2 className="text-sm font-bold">Chronological Site Photographs & Inspections</h2>
            <pre className="text-xs bg-stone-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify({ site_photographs: timeline.site_photographs, inspections: timeline.inspections, discrepancy_alerts: timeline.discrepancy_alerts }, null, 2)}</pre>
          </div>
        </div>
      )}
    </div>
  );
}
