import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";

export default function ImportPatient() {
  const [sources, setSources] = useState([]);
  const [sourceId, setSourceId] = useState("");
  const [externalId, setExternalId] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [importing, setImporting] = useState(false);
  const [roiSigned, setRoiSigned] = useState(false);
  const [roiSignedBy, setRoiSignedBy] = useState("");
  const nav = useNavigate();

  useEffect(() => {
    api.externalSources()
      .then((s) => { setSources(s); if (s.length) setSourceId(s[0].id); })
      .catch((e) => setErr(e.message));
  }, []);

  // Pre-fill the patient name on the ROI line when we get a preview
  useEffect(() => {
    if (preview && preview.patient_preview?.name && !roiSignedBy) {
      setRoiSignedBy(preview.patient_preview.name);
    }
  }, [preview]); // eslint-disable-line react-hooks/exhaustive-deps

  async function doLookup(e) {
    e.preventDefault();
    setBusy(true); setErr(""); setPreview(null);
    setRoiSigned(false); setRoiSignedBy("");
    try {
      const data = await api.externalLookup(sourceId, externalId.trim());
      setPreview(data);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function doImport() {
    if (!roiSigned) {
      setErr("Patient must sign the Release of Information (ROI) before importing.");
      return;
    }
    setImporting(true); setErr("");
    try {
      const res = await api.externalImport(sourceId, externalId.trim(), true, roiSignedBy || null);
      nav(`/patient/${res.patient.id}`);
    } catch (e) {
      setErr(e.message);
      setImporting(false);
    }
  }

  const totalRecords = preview
    ? Object.values(preview.available_resources).reduce((a, b) => a + b, 0)
    : 0;

  return (
    <div className="page">
      <h2>Sync Patient from External EHR</h2>
      <p className="muted" style={{ maxWidth: 640 }}>
        Pull a patient's records from another clinic over FHIR. Their full history —
        conditions, medications, encounters, observations, procedures, and family history —
        will be merged into this clinic's view, with every record tagged by its originating source.
      </p>

      <div className="import-card">
        <form onSubmit={doLookup} className="import-form">
          <label>
            Source EHR
            <select value={sourceId} onChange={(e) => setSourceId(e.target.value)} required>
              {sources.length === 0 && <option value="">— no external EHRs configured —</option>}
              {sources.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          </label>

          <label>
            Patient ID at that EHR
            <input
              value={externalId}
              onChange={(e) => setExternalId(e.target.value)}
              placeholder="e.g. p-alice-123"
              required
            />
          </label>

          <button type="submit" className="btn-primary" disabled={busy || !sourceId || !externalId.trim()}>
            {busy ? "Looking up…" : "Look up"}
          </button>
        </form>

        {err && <div className="error">{err}</div>}

        {preview && (
          <div className="preview">
            <h3>Found at {preview.source.name}</h3>
            <div className="preview-patient">
              <div className="avatar">{(preview.patient_preview.name || "?").slice(0, 1)}</div>
              <div>
                <div className="patient-name">{preview.patient_preview.name}</div>
                <div className="patient-meta">
                  {preview.patient_preview.gender} &middot;{" "}
                  {preview.patient_preview.age != null
                    ? `${preview.patient_preview.age} y`
                    : "—"}
                </div>
                <div className="patient-id">External ID: {preview.patient_preview.id}</div>
              </div>
            </div>

            <div className="preview-counts">
              <div><strong>{preview.available_resources.Condition}</strong> conditions</div>
              <div><strong>{preview.available_resources.MedicationRequest}</strong> medications</div>
              <div><strong>{preview.available_resources.Encounter}</strong> encounters</div>
              <div><strong>{preview.available_resources.Observation}</strong> observations</div>
              <div><strong>{preview.available_resources.Procedure}</strong> procedures</div>
              <div><strong>{preview.available_resources.FamilyMemberHistory}</strong> family history entries</div>
            </div>

            {preview.already_in_local_store && (
              <div className="info-banner">
                This patient already exists locally. Importing will merge new records
                (existing records with matching IDs are skipped).
              </div>
            )}

            {/* ROI consent gate — required before the Import button enables */}
            <div className="roi-box">
              <div className="roi-header">
                <strong>HIPAA Release of Information (ROI)</strong>
                <span className="required">Required</span>
              </div>
              <p className="roi-text">
                Before pulling {totalRecords} records ({preview.available_resources.Condition} conditions,
                {" "}{preview.available_resources.MedicationRequest} medications,
                {" "}{preview.available_resources.Encounter} encounters,
                {" "}{preview.available_resources.Observation} observations,
                {" "}{preview.available_resources.Procedure} procedures, and
                {" "}{preview.available_resources.FamilyMemberHistory} family history entries)
                from <strong>{preview.source.name}</strong>, the patient must sign a Release
                of Information form authorizing this clinic to access their records at the
                source clinic.
              </p>

              <label className="roi-name-label">
                Signed by (patient name as it appears on the form)
                <input
                  value={roiSignedBy}
                  onChange={(e) => setRoiSignedBy(e.target.value)}
                  placeholder="Patient's full name"
                />
              </label>

              <label className="roi-checkbox">
                <input
                  type="checkbox"
                  checked={roiSigned}
                  onChange={(e) => setRoiSigned(e.target.checked)}
                />
                <span>
                  I attest that the patient has signed a Release of Information authorizing
                  records release from {preview.source.name} to this clinic, and a copy has
                  been retained in their chart.
                </span>
              </label>
            </div>

            <button
              onClick={doImport}
              disabled={importing || !roiSigned}
              className="btn-primary"
              title={!roiSigned ? "Patient must sign ROI before import" : ""}
            >
              {importing
                ? "Importing…"
                : !roiSigned
                ? "Sign ROI to enable import"
                : preview.already_in_local_store
                ? "Merge records"
                : "Import patient"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
