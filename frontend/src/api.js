const API_BASE = "http://localhost:8000";

function getToken() { return localStorage.getItem("token"); }
function setToken(t) { if (t) localStorage.setItem("token", t); else localStorage.removeItem("token"); }

async function request(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  const tok = getToken();
  if (tok) headers["Authorization"] = `Bearer ${tok}`;
  if (opts.body && typeof opts.body === "object" && !(opts.body instanceof URLSearchParams)) {
    opts.body = JSON.stringify(opts.body);
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`${API_BASE}${path}`, { ...opts, headers });
  if (res.status === 401) { setToken(null); throw new Error("Unauthorized"); }
  if (!res.ok) {
    let detail;
    try { detail = (await res.json()).detail; } catch { detail = await res.text(); }
    throw new Error(detail || `API ${res.status}`);
  }
  return res.json();
}

export const api = {
  setToken, getToken,
  async login(username, password) {
    const body = new URLSearchParams({ username, password });
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    });
    if (!res.ok) throw new Error("Login failed");
    const data = await res.json();
    setToken(data.access_token);
    return data.clinician;
  },
  me: () => request("/auth/me"),
  patients: (q) => request(`/api/patients${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  patient: (id) => request(`/api/patients/${id}`),
  conditions: (id) => request(`/api/patients/${id}/conditions`),
  medications: (id) => request(`/api/patients/${id}/medications`),
  encounters: (id) => request(`/api/patients/${id}/encounters`),
  observations: (id) => request(`/api/patients/${id}/observations`),
  procedures: (id) => request(`/api/patients/${id}/procedures`),
  familyHistory: (id) => request(`/api/patients/${id}/family-history`),
  externalSources: () => request("/api/external/sources"),
  externalLookup: (source_id, external_patient_id) =>
    request("/api/external/lookup", { method: "POST", body: { source_id, external_patient_id } }),
  externalImport: (source_id, external_patient_id, roi_signed, roi_signed_by) =>
    request("/api/external/import", {
      method: "POST",
      body: { source_id, external_patient_id, roi_signed, roi_signed_by },
    }),
  importLog: () => request("/api/import-log"),
};
