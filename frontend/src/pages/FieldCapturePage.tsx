import { useEffect, useRef, useState } from "react";
import { uploadObservation, type ObservationOut } from "../api/client";
import {
  computeBlobSha256,
  listQueuedPhotos,
  queueOfflinePhoto,
  removeQueuedPhoto,
  type QueuedPhotoRecord,
} from "../utils/offlinePhotoQueue";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export function FieldCapturePage() {
  const [projectId, setProjectId] = useState("ODRRP-2026-014");
  const [contractId, setContractId] = useState("PMGSY-UP-031");
  const [milestoneId, setMilestoneId] = useState("M1");
  const [lat, setLat] = useState("20.1800");
  const [lon, setLon] = useState("85.6200");
  const [accuracy, setAccuracy] = useState("15");
  const [note, setNote] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [captureMethod, setCaptureMethod] = useState<"live_camera" | "file_upload">("file_upload");
  const [captureToken, setCaptureToken] = useState("");
  const [locationResult, setLocationResult] = useState("");
  const [cameraActive, setCameraActive] = useState(false);
  const [result, setResult] = useState<ObservationOut | null>(null);
  const [photoRes, setPhotoRes] = useState<Record<string, unknown> | null>(null);
  const [queue, setQueue] = useState<QueuedPhotoRecord[]>([]);
  const [error, setError] = useState("");
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const token = localStorage.getItem("pw_token") ?? "";

  const refreshQueue = async () => {
    setQueue(await listQueuedPhotos());
  };

  const syncQueuedPhotos = async () => {
    if (!token) return;
    const items = await listQueuedPhotos();
    for (const item of items) {
      if (item.status === "uploaded") continue;
      try {
        await queueOfflinePhoto({ ...item, status: "uploading" });
        const fd = new FormData();
        fd.append("capture_method", item.captureMethod);
        if (item.captureToken) fd.append("capture_token", item.captureToken);
        fd.append("lat", item.lat);
        fd.append("lon", item.lon);
        fd.append("gps_accuracy_m", item.accuracy);
        fd.append("milestone_id", item.milestoneId);
        fd.append("device_captured_at", item.deviceCapturedAt);
        fd.append("notes", item.notes);
        fd.append("file", new File([item.blob], item.filename, { type: item.mimeType }));
        const res = await fetch(`${API_BASE}/egov/projects/${encodeURIComponent(item.projectId)}/photos/capture`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          body: fd,
        });
        if (res.ok) {
          setPhotoRes(await res.json());
          await removeQueuedPhoto(item.id);
        } else {
          await queueOfflinePhoto({ ...item, status: "failed", error: `HTTP ${res.status}` });
        }
      } catch {
        await queueOfflinePhoto({ ...item, status: "failed", error: "Network unreachable" });
      }
    }
    await refreshQueue();
  };

  useEffect(() => {
    refreshQueue();
    const onOnline = () => {
      void syncQueuedPhotos();
    };
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, []);

  const handleVerifyLocation = async () => {
    setError("");
    if (!token) {
      setError("Sign in as Site Engineer or Contractor to verify location against project geometry.");
      return;
    }
    const res = await fetch(`${API_BASE}/egov/projects/${encodeURIComponent(projectId)}/location/verify`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ lat: Number(lat), lon: Number(lon), accuracy_m: Number(accuracy) }),
    });
    const body = await res.json().catch(() => ({}));
    setLocationResult(body.result_status ?? "Verification failed");
  };

  const handleUseGps = () => {
    if (!navigator.geolocation) {
      setError("Geolocation is not supported by this browser.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(pos.coords.latitude.toFixed(6));
        setLon(pos.coords.longitude.toFixed(6));
        setAccuracy(pos.coords.accuracy.toFixed(1));
        setError("");
      },
      (err) => setError(`LOCATION PERMISSION DENIED / GPS error: ${err.message}`),
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  const handleStartCamera = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Browser camera access is unavailable on this device. Use Uploaded Evidence fallback below.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      if (token && navigator.onLine) {
        const tokRes = await fetch(`${API_BASE}/egov/projects/${encodeURIComponent(projectId)}/photos/capture-session`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        });
        if (tokRes.ok) {
          const tokData = await tokRes.json();
          setCaptureToken(tokData.capture_token ?? "");
        }
      }
      setCameraActive(true);
      handleUseGps();
    } catch {
      setError("Camera permission denied. Cannot capture verified live camera photograph.");
    }
  };

  const handleSnapFrame = () => {
    if (!videoRef.current) return;
    const canvas = document.createElement("canvas");
    canvas.width = videoRef.current.videoWidth || 640;
    canvas.height = videoRef.current.videoHeight || 480;
    canvas.getContext("2d")?.drawImage(videoRef.current, 0, 0);
    canvas.toBlob((blob) => {
      if (blob) {
        setFile(new File([blob], `live_capture_${Date.now()}.jpg`, { type: "image/jpeg" }));
        setCaptureMethod("live_camera");
        setCameraActive(false);
      }
    }, "image/jpeg");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please capture or select a site photo.");
      return;
    }
    setError("");
    const capturedAt = new Date().toISOString();
    if (token) {
      const sha256 = await computeBlobSha256(file);
      if (!navigator.onLine) {
        try {
          await queueOfflinePhoto({
            id: `Q-${Date.now()}`,
            projectId,
            milestoneId,
            captureMethod,
            captureToken: captureToken || undefined,
            lat,
            lon,
            accuracy,
            notes: note,
            deviceCapturedAt: capturedAt,
            sha256,
            filename: file.name,
            mimeType: file.type || "image/jpeg",
            blob: file,
            status: "pending",
          });
          await refreshQueue();
          setError("Offline: photograph queued in IndexedDB for automatic sync.");
        } catch (err) {
          setError(err instanceof Error ? `Offline storage failure: ${err.message}` : "Offline storage failure");
        }
        return;
      }
      try {
        const fd = new FormData();
        fd.append("capture_method", captureMethod);
        if (captureToken) fd.append("capture_token", captureToken);
        fd.append("lat", lat);
        fd.append("lon", lon);
        fd.append("gps_accuracy_m", accuracy);
        fd.append("milestone_id", milestoneId);
        fd.append("device_captured_at", capturedAt);
        fd.append("notes", note);
        fd.append("file", file);
        const res = await fetch(`${API_BASE}/egov/projects/${encodeURIComponent(projectId)}/photos/capture`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          body: fd,
        });
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          setError(body.detail ?? "Photo submission failed");
          return;
        }
        setPhotoRes(body);
      } catch {
        await queueOfflinePhoto({
          id: `Q-${Date.now()}`,
          projectId,
          milestoneId,
          captureMethod,
          captureToken: captureToken || undefined,
          lat,
          lon,
          accuracy,
          notes: note,
          deviceCapturedAt: capturedAt,
          sha256,
          filename: file.name,
          mimeType: file.type || "image/jpeg",
          blob: file,
          status: "pending",
        });
        await refreshQueue();
        setError("Network error: photograph saved in IndexedDB offline queue.");
      }
    } else {
      try {
        const obsForm = new FormData();
        obsForm.append("file", file);
        obsForm.append("note", note);
        obsForm.append("lat", lat);
        obsForm.append("lon", lon);
        const out = await uploadObservation(obsForm, contractId);
        setResult(out);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Upload failed");
      }
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      <div className="border-b border-[#e4e2da] pb-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
          Field Inspection Wing
        </p>
        <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
          Site Engineer &amp; Daily Photo Capture
        </h1>
        <p className="text-sm text-[#475569] mt-1.5">
          Verify GPS location against the approved road corridor and capture live geotagged site photographs (with IndexedDB offline queue).
        </p>
      </div>

      <form onSubmit={handleSubmit} className="dossier-card p-6 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label htmlFor="field-project" className="block text-xs font-semibold text-[#57534e] mb-1">
              Project ID
            </label>
            <input
              id="field-project"
              type="text"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="field-contract" className="block text-xs font-semibold text-[#57534e] mb-1">
              Contract ID
            </label>
            <input
              id="field-contract"
              type="text"
              value={contractId}
              onChange={(e) => setContractId(e.target.value)}
              className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="field-milestone" className="block text-xs font-semibold text-[#57534e] mb-1">
              Milestone
            </label>
            <input
              id="field-milestone"
              type="text"
              value={milestoneId}
              onChange={(e) => setMilestoneId(e.target.value)}
              className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <input type="text" aria-label="Latitude" value={lat} onChange={(e) => setLat(e.target.value)} className="rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm font-mono-tabular" />
          <input type="text" aria-label="Longitude" value={lon} onChange={(e) => setLon(e.target.value)} className="rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm font-mono-tabular" />
          <input type="text" aria-label="GPS Accuracy (m)" value={accuracy} onChange={(e) => setAccuracy(e.target.value)} className="rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm font-mono-tabular" />
        </div>

        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={handleStartCamera} className="rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white">
            CAPTURE SITE PHOTO
          </button>
          <button type="button" onClick={handleUseGps} className="rounded-lg border border-[#e5e2dc] bg-white px-3 py-2 text-xs font-medium">
            Refresh GPS
          </button>
          <button type="button" onClick={handleVerifyLocation} className="rounded-lg border border-[#e5e2dc] bg-white px-3 py-2 text-xs font-medium">
            Verify Project Location
          </button>
          {locationResult && <span className="self-center text-xs font-mono-tabular font-semibold">{locationResult}</span>}
        </div>

        {cameraActive && (
          <div className="space-y-2">
            <video ref={videoRef} autoPlay playsInline className="w-full max-h-64 rounded-lg border border-[#e5e2dc] bg-black" />
            <button type="button" onClick={handleSnapFrame} className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white">
              Snap Verified Frame
            </button>
          </div>
        )}

        <div>
          <label htmlFor="field-file" className="block text-xs font-semibold text-[#57534e] mb-1">
            Uploaded Evidence Fallback (Marked as uploaded evidence, not live camera capture)
          </label>
          <input
            id="field-file"
            type="file"
            accept="image/jpeg,image/png"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setCaptureMethod("file_upload");
            }}
            className="block w-full text-sm"
          />
        </div>

        <textarea
          rows={2}
          placeholder="Inspection / progress notes"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
        />

        <button type="submit" className="rounded-lg bg-[#141413] px-4 py-2 text-sm font-semibold text-white">
          Submit Site Evidence
        </button>

        {error && <p className="text-xs text-[#b91c1c]">{error}</p>}
        {photoRes && <pre className="text-xs bg-stone-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify(photoRes, null, 2)}</pre>}
        {result && <p className="text-xs text-emerald-700">Uploaded observation #{result.id}</p>}
      </form>

      {queue.length > 0 && (
        <div className="dossier-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold">Offline IndexedDB Upload Queue ({queue.length})</h2>
            <button type="button" onClick={syncQueuedPhotos} className="rounded-md bg-[#141413] px-3 py-1.5 text-xs font-semibold text-white">
              Sync Queued Photos
            </button>
          </div>
          <ul className="space-y-2 text-xs">
            {queue.map((q) => (
              <li key={q.id} className="rounded border border-[#e5e2dc] p-2 flex justify-between">
                <span>{q.filename} ({q.projectId}) · {q.deviceCapturedAt}</span>
                <span className="font-mono-tabular font-semibold">{q.status}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
