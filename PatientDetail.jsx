import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";

function fmtDate(s) {
  if (!s) return "—";
  try { return new Date(s).toLocaleDateString(); } catch { return s; }
}

function SourceCell({ source }) {
  if (!source) return <span className="muted">—</span>;
  const isLocal = source.toLowerCase().includes("this clinic");
  return <span className={`chip ${isLocal ? "chip-local" : "chip-external"}`}>{source}</span>;
}

export default function PatientDetail() {
  const { id } = useParams();
  const [patient, setPatient] = useState(null);
  const [conditions, setConditions] = useState([]);
  const [meds, setMeds] = useState([]);
  const [encs, setEncs] = useState([]);
  const [obs, setObs] = useState([]);
  const [procs, setProcs] = useState([]);
  const [family, setFamily] = useState([]);
  const [tab, setTab] = useState("conditions");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErr("");
    Promise.all([
      api.patient(id),
      api.conditions(id),
      api.medications(id),
      api.encounters(id),
      api.observations(id),
      api.procedures(id),
      api.familyHistory(id),
    ])
      .then(([p, c, m, e, o, pr, fh]) => {
        if (cancelled) return;
        setPatient(p); setConditions(c); setMeds(m);
        setEncs(e); setObs(o); setProcs(pr); setFamily(fh);
      })
      .catch((e) => !cancelled && setErr(e.message))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [id]);

  if (loading) return <div className="page muted">Loading…</div>;
  if (err) return <div className="page error">Error: {err}</div>;
  if (!patient) return <div className="page">Not found</div>;

  const vitals = obs.filter((o) => (o.category || "").toLowerCase().includes("vital"));
  const counts = {
    conditions: conditions.length,
    medications: meds.length,
    encounters: encs.length,
    observations: obs.length,
    procedures: procs.length,
    family: family.length,
  };

  const tabDefs = [
    ["conditions", "Conditions", counts.conditions],
    ["medications", "Medications", counts.medications],
    ["encounters", "Encounters", counts.encounters],
    ["observations", "Observations", counts.observations],
    ["procedures", "Procedures", counts.procedures],
    ["family", "Family History", counts.family],
  ];

  return (
    <div className="page">
      <Link to="/" className="back">← Back to patients</Link>

      <div className="patient-header">
        <div className="avatar avatar-lg">{(patient.name || "?").slice(0, 1)}</div>
        <div style={{ flex: 1 }}>
          <h2>{patient.name}</h2>
          <div className="patient-meta">
            {patient.gender} &middot; born {fmtDate(patient.birthDate)}
            {patient.age != null ? ` (${patient.age} y)` : ""}
            {patient.city ? ` · ${patient.city}, ${patient.state || ""}` : ""}
          </div>
          <div className="patient-id">ID: {patient.id}</div>
          {patient.sources && patient.sources.length > 0 && (
            <div className="source-chips" style={{ marginTop: 8 }}>
              <span className="muted" style={{ fontSize: 12, marginRight: 4 }}>Records from:</span>
              {patient.sources.map((s) => (
                <span key={s} className={`chip ${s.toLowerCase().includes("this clinic") ? "chip-local" : "chip-external"}`}>
                  {s}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="summary-row summary-row-6">
        {tabDefs.map(([key, label, n]) => (
          <div key={key} className="kpi">
            <div className="kpi-n">{n}</div>
            <div className="kpi-l">{label}</div>
          </div>
        ))}
      </div>

      <div className="tabs">
        {tabDefs.map(([key, label, n]) => (
          <button key={key} className={`tab ${tab === key ? "active" : ""}`} onClick={() => setTab(key)}>
            {label} ({n})
          </button>
        ))}
      </div>

      <div className="tab-content">
        {tab === "conditions" && (
          <Table empty="No conditions on record."
            cols={["Condition", "Status", "Onset", "Resolved", "Source"]}
            rows={conditions.map((c) => [
              c.name || "—",
              c.clinicalStatus || "—",
              fmtDate(c.onset),
              fmtDate(c.abatement),
              <SourceCell source={c.source} />,
            ])} />
        )}
        {tab === "medications" && (
          <Table empty="No medications on record."
            cols={["Medication", "Status", "Authored", "Intent", "Source"]}
            rows={meds.map((m) => [
              m.medication || "—", m.status || "—", fmtDate(m.authoredOn),
              m.intent || "—", <SourceCell source={m.source} />,
            ])} />
        )}
        {tab === "encounters" && (
          <Table empty="No encounters on record."
            cols={["Type", "Class", "Status", "Start", "End", "Reason", "Source"]}
            rows={encs.map((e) => [
              e.type || "—", e.class || "—", e.status || "—",
              fmtDate(e.start), fmtDate(e.end), e.reason || "—",
              <SourceCell source={e.source} />,
            ])} />
        )}
        {tab === "observations" && (
          <div>
            {vitals.length > 0 && (
              <>
                <h3 className="section-h">Vitals</h3>
                <Table empty=""
                  cols={["Observation", "Value", "Date", "Source"]}
                  rows={vitals.map((o) => [
                    o.name || "—", formatObsValue(o), fmtDate(o.effective),
                    <SourceCell source={o.source} />,
                  ])} />
                <h3 className="section-h">Other observations</h3>
              </>
            )}
            <Table empty="No observations on record."
              cols={["Observation", "Category", "Value", "Date", "Source"]}
              rows={obs.filter((o) => !vitals.includes(o)).map((o) => [
                o.name || "—", o.category || "—", formatObsValue(o),
                fmtDate(o.effective), <SourceCell source={o.source} />,
              ])} />
          </div>
        )}
        {tab === "procedures" && (
          <Table empty="No procedures on record."
            cols={["Procedure", "Status", "Performed", "Reason", "Source"]}
            rows={procs.map((p) => [
              p.name || "—", p.status || "—", fmtDate(p.performed),
              p.reason || "—", <SourceCell source={p.source} />,
            ])} />
        )}
        {tab === "family" && (
          <FamilyHistory entries={family} />
        )}
      </div>
    </div>
  );
}

function FamilyHistory({ entries }) {
  if (entries.length === 0) {
    return <div className="empty muted">No family history on record.</div>;
  }
  return (
    <div className="family-list">
      {entries.map((e) => (
        <div key={e.id} className="family-card">
          <div className="family-head">
            <span className="family-relation">{e.relationship || "Unknown relation"}</span>
            {e.sex && <span className="muted">&middot; {e.sex}</span>}
            {e.deceased && <span className="chip chip-warn" style={{ marginLeft: 6 }}>Deceased</span>}
            <span style={{ marginLeft: "auto" }}>
              <SourceCell source={e.source} />
            </span>
          </div>
          {e.conditions && e.conditions.length > 0 ? (
            <ul className="family-conditions">
              {e.conditions.map((c, i) => (
                <li key={i}>
                  <strong>{c.name}</strong>
                  {c.onsetAge ? <span className="muted"> &middot; onset at {c.onsetAge}</span> : null}
                  {c.outcome ? <span className="muted"> &middot; outcome: {c.outcome}</span> : null}
                </li>
              ))}
            </ul>
          ) : (
            <div className="muted">No conditions reported.</div>
          )}
        </div>
      ))}
    </div>
  );
}

function formatObsValue(o) {
  if (o.components && o.components.length > 0) {
    return o.components
      .map((c) => `${c.name}: ${c.value ?? "—"}${c.unit ? " " + c.unit : ""}`)
      .join(" / ");
  }
  if (o.value == null) return "—";
  return `${o.value}${o.unit ? " " + o.unit : ""}`;
}

function Table({ cols, rows, empty }) {
  if (rows.length === 0) return <div className="empty muted">{empty}</div>;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{r.map((cell, j) => <td key={j}>{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
