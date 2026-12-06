import { useEffect, useState } from "react";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface PublicProject {
  project_id: string;
  name: string;
  department: string;
  district: string;
  state: string;
  road_length_km: number;
  approved_budget: number;
  status: string;
  awarded_cost: number | null;
  verified_progress_pct: number;
}

export function PublicPortalPage() {
  const [projects, setProjects] = useState<PublicProject[]>([]);
  const [query, setQuery] = useState("");
  const [district, setDistrict] = useState("");
  const [complaintProject, setComplaintProject] = useState("");
  const [complaintCat, setComplaintCat] = useState("construction_quality");
  const [complaintDesc, setComplaintDesc] = useState("");
  const [complaintRef, setComplaintRef] = useState("");
  const [trackRef, setTrackRef] = useState("");
  const [tracked, setTracked] = useState<Record<string, unknown> | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<Record<string, unknown> | null>(null);

  const openDetail = async (projectId: string) => {
    const res = await fetch(`${API_BASE}/public/projects/${encodeURIComponent(projectId)}`);
    if (res.ok) {
      setSelectedDetail(await res.json());
    }
  };

  const loadProjects = (qVal = query, dVal = district) => {
    const params = new URLSearchParams();
    if (qVal.trim()) params.set("q", qVal.trim());
    if (dVal.trim()) params.set("district", dVal.trim());
    fetch(`${API_BASE}/public/projects?${params.toString()}`)
      .then((r) => (r.ok ? r.json() : []))
      .then(setProjects)
      .catch(() => setProjects([]));
  };

  useEffect(() => {
    loadProjects("", "");
  }, []);

  const handleComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch(`${API_BASE}/public/complaints`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: complaintProject || undefined,
        category: complaintCat,
        description: complaintDesc,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      setComplaintRef(data.reference_no);
      setComplaintDesc("");
    }
  };

  const handleTrack = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trackRef.trim()) return;
    const res = await fetch(`${API_BASE}/public/complaints/${encodeURIComponent(trackRef.trim())}`);
    if (res.ok) {
      setTracked(await res.json());
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-[#e4e2da] pb-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
          Citizen Transparency
        </p>
        <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
          Public Road Project Overview
        </h1>
        <p className="text-sm text-[#475569] mt-1.5 max-w-2xl">
          Approved public disclosure portal. Confidential bids, PAN/bank records, and internal audit
          alerts are never exposed here.
        </p>
      </div>

      <div className="dossier-card p-4 flex flex-wrap gap-3 items-center">
        <input
          type="text"
          placeholder="Search Project ID, Road, District..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="flex-1 min-w-[200px] rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
        />
        <input
          type="text"
          placeholder="Filter District"
          value={district}
          onChange={(e) => setDistrict(e.target.value)}
          className="rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
        />
        <button
          type="button"
          onClick={() => loadProjects()}
          className="rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white"
        >
          Search Projects
        </button>
      </div>

      {projects.length === 0 ? (
        <div className="dossier-card p-6 text-sm text-[#57534e]">
          No published public e-governance projects in the current database yet.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {projects.map((p) => (
            <div key={p.project_id} className="dossier-card p-5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-mono-tabular text-xs font-semibold text-[#57534e]">{p.project_id}</span>
                <span className="rounded-full border border-[#e5e2dc] px-2.5 py-0.5 text-[11px] font-medium">
                  {p.status}
                </span>
              </div>
              <h2 className="text-base font-semibold text-[#141413]">{p.name}</h2>
              <p className="text-xs text-[#57534e]">
                {p.department} · {p.district}, {p.state} · {p.road_length_km} km
              </p>
              <div className="flex justify-between pt-2 border-t border-[#e5e2dc] text-xs font-mono-tabular">
                <span>Budget: ₹{(p.approved_budget / 1e7).toFixed(2)} Cr</span>
                <span>Verified Progress: {p.verified_progress_pct.toFixed(1)}%</span>
              </div>
              <button
                type="button"
                onClick={() => openDetail(p.project_id)}
                className="text-xs font-semibold underline text-[#141413]"
              >
                View Full Public Project Details
              </button>
            </div>
          ))}
        </div>
      )}

      {selectedDetail && (
        <div className="dossier-card p-5 space-y-2">
          <div className="flex justify-between items-center">
            <h2 className="text-sm font-bold">Public Project Record: {String(selectedDetail.project_id)}</h2>
            <button type="button" onClick={() => setSelectedDetail(null)} className="text-xs underline">
              Close
            </button>
          </div>
          <pre className="text-xs bg-stone-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify(selectedDetail, null, 2)}</pre>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <form onSubmit={handleComplaint} className="dossier-card p-5 space-y-3">
          <h2 className="text-sm font-bold">Submit Public Complaint / Irregularity Report</h2>
          <input type="text" placeholder="Project ID (optional)" value={complaintProject} onChange={(e) => setComplaintProject(e.target.value)} className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-xs" />
          <select value={complaintCat} onChange={(e) => setComplaintCat(e.target.value)} className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-xs">
            <option value="construction_quality">Construction Quality</option>
            <option value="incomplete_work">Incomplete Road Work</option>
            <option value="incorrect_info">Incorrect Project Information</option>
          </select>
          <textarea required minLength={5} rows={2} placeholder="Describe the issue..." value={complaintDesc} onChange={(e) => setComplaintDesc(e.target.value)} className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-xs" />
          <button type="submit" className="rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white">Submit Complaint</button>
          {complaintRef && <p className="text-xs text-emerald-700 font-mono-tabular">Reference ID: {complaintRef}</p>}
        </form>

        <form onSubmit={handleTrack} className="dossier-card p-5 space-y-3">
          <h2 className="text-sm font-bold">Track Complaint Status</h2>
          <div className="flex gap-2">
            <input type="text" placeholder="Complaint Reference (e.g. CMP-...)" value={trackRef} onChange={(e) => setTrackRef(e.target.value)} className="flex-1 rounded-lg border border-[#e5e2dc] px-3 py-2 text-xs" />
            <button type="submit" className="rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white">Track</button>
          </div>
          {tracked && <pre className="text-xs bg-stone-50 p-3 rounded-lg">{JSON.stringify(tracked, null, 2)}</pre>}
        </form>
      </div>
    </div>
  );
}
