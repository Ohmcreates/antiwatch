/** IndexedDB offline queue for geotagged site photographs with SHA-256 deduplication. */

export interface QueuedPhotoRecord {
  id: string;
  projectId: string;
  milestoneId: string;
  captureMethod: "live_camera" | "file_upload";
  captureToken?: string;
  lat: string;
  lon: string;
  accuracy: string;
  notes: string;
  deviceCapturedAt: string;
  sha256: string;
  filename: string;
  mimeType: string;
  blob: Blob;
  status: "pending" | "uploading" | "uploaded" | "failed";
  error?: string;
}

const DB_NAME = "pw_offline_evidence";
const STORE_NAME = "pending_photos";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("IndexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("IndexedDB open failed"));
  });
}

export async function computeBlobSha256(blob: Blob): Promise<string> {
  if (typeof crypto !== "undefined" && crypto.subtle && typeof blob.arrayBuffer === "function") {
    const buf = await blob.arrayBuffer();
    const digest = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  }
  return `len-${blob.size}-${Date.now()}`;
}

export async function queueOfflinePhoto(rec: QueuedPhotoRecord): Promise<void> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    const store = tx.objectStore(STORE_NAME);
    store.put(rec);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error("IndexedDB write failed"));
  });
}

export async function listQueuedPhotos(): Promise<QueuedPhotoRecord[]> {
  try {
    const db = await openDb();
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readonly");
      const req = tx.objectStore(STORE_NAME).getAll();
      req.onsuccess = () => resolve((req.result as QueuedPhotoRecord[]) ?? []);
      req.onerror = () => reject(req.error);
    });
  } catch {
    return [];
  }
}

export async function removeQueuedPhoto(id: string): Promise<void> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(id);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}
