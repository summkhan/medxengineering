import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";

export default function PatientList() {
  const [patients, setPatients] = useState([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const t = setTimeout(() => {
      api.patients(query)
        .then((d) => { if (!cancelled) setPatients(d); })
        .catch((e) => { if (!cancelled) setErr(e.message); })
        .finally(() => { if (!cancelled) setLoading(false); });
    }, 200);
    return () => { cancelled = true; clearTimeout(t); };
  }, [query]);

  return (
    <div className="page">
      <div className="page-header">
        <h2>Patients</h2>
        <div className="page-header-actions">
          <input
            className="search"
            placeholder="Search by name or patient ID…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <Link to="/import" className="btn-primary btn-link">+ Add patient from another EHR</Link>
        </div>
      </div>

      {err && <div className="error">{err}</div>}
      {loading ? (
        <div className="muted">Loading patients…</div>
      ) : patients.length === 0 ? (
        <div className="empty">
          <p>No patients found.</p>
          <p className="muted">
            Drop Synthea bundles into <code>synthea-data/clinic-b/fhir/</code>, or click
            <strong> + Add patient from another EHR</strong> above to import one from a partner clinic.
          </p>
        </div>
      ) : (
        <div className="patient-grid">
          {patients.map((p) => (
            <Link to={`/patient/${p.id}`} key={p.id} className="patient-card">
              <div className="avatar">{(p.name || "?").slice(0, 1)}</div>
              <div className="patient-info">
                <div className="patient-name">{p.name}</div>
                <div className="patient-meta">
                  {p.gender} &middot; {p.age != null ? `${p.age} y` : "—"}
                  {p.city ? ` · ${p.city}, ${p.state || ""}` : ""}
                </div>
                <div className="patient-id">ID: {p.id}</div>
                {p.sources && p.sources.length > 0 && (
                  <div className="source-chips">
                    {p.sources.map((s) => (
                      <span key={s} className={`chip ${s.toLowerCase().includes("this clinic") ? "chip-local" : "chip-external"}`}>
                        {s}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
