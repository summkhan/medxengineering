"""
Lightweight FHIR-style API for the Interoperability demo.

This is the interoperability hub for a single clinic ("Clinic B").
- Loads its OWN Synthea bundles on startup (its local EHR).
- Knows about external EHR endpoints (other clinics' FHIR servers).
- Can look up a patient at an external EHR and IMPORT their full record,
  tagging each resource with provenance so the clinician sees where it came from.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import bcrypt
import httpx
import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel


def _hash(pw: str) -> bytes:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt())


def _verify(pw: str, hashed: bytes) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed)
    except ValueError:
        return False


# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
DATA_DIR = Path(os.getenv("SYNTHEA_DATA_DIR", "../synthea-data/clinic-b/fhir")).resolve()
JWT_SECRET = os.getenv("JWT_SECRET", "demo-secret-change-me")
JWT_ALGO = "HS256"
TOKEN_TTL_MIN = 60

LOCAL_SOURCE = {
    "id": "clinic-b",
    "name": "Clinic B — Riverside Health (this clinic)",
    "fhir_base": None,  # local store
}

# External EHRs the platform can pull from.
# In production these would come from a directory like CommonWell / Carequality / TEFCA.
EXTERNAL_EHRS: List[Dict[str, str]] = [
    {
        "id": "clinic-a",
        "name": "Clinic A — Sunset Medical Center",
        "fhir_base": os.getenv("EXTERNAL_EHR_A_URL", "http://localhost:8001"),
    },
]


CLINICIANS = {
    "drsmith": {
        "name": "Dr. Alice Smith",
        "role": "Attending Physician",
        "password_hash": _hash("demo123"),
    },
    "drjones": {
        "name": "Dr. Bob Jones",
        "role": "Cardiologist",
        "password_hash": _hash("demo123"),
    },
}

# ----------------------------------------------------------------------------
# In-memory FHIR store
# Resources carry a "_source" annotation tracking the originating clinic +
# the time they were imported. This is how we show provenance in the UI.
# ----------------------------------------------------------------------------
STORE: Dict[str, Dict[str, Any]] = {
    "patients": {},      # patient_id -> Patient resource (annotated)
    "by_patient": {},    # patient_id -> { resourceType: [resources] }
    "import_log": [],    # audit trail of imports
}


def _annotate(resource: dict, source_id: str, source_name: str) -> dict:
    """Stamp a resource with its origin so we can show provenance later."""
    resource["_source"] = {
        "id": source_id,
        "name": source_name,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
    }
    return resource


def _index_bundle(bundle: dict, source_id: str, source_name: str) -> Optional[str]:
    """Index one FHIR bundle. Returns the patient id (or None)."""
    entries = bundle.get("entry", [])
    patient_id = None
    for e in entries:
        r = e.get("resource", {})
        if r.get("resourceType") == "Patient":
            patient_id = r.get("id")
            STORE["patients"][patient_id] = _annotate(dict(r), source_id, source_name)
            STORE["by_patient"].setdefault(patient_id, {})
            break
    if not patient_id:
        return None
    bucket = STORE["by_patient"][patient_id]
    for e in entries:
        r = e.get("resource", {})
        rt = r.get("resourceType")
        if not rt or rt == "Patient":
            continue
        bucket.setdefault(rt, []).append(_annotate(dict(r), source_id, source_name))
    return patient_id


def load_local_data() -> int:
    """Load this clinic's own Synthea bundles on startup."""
    STORE["patients"].clear()
    STORE["by_patient"].clear()
    STORE["import_log"].clear()
    if not DATA_DIR.exists():
        print(f"[ingest] Data directory not found: {DATA_DIR}")
        return 0
    n = 0
    for f in sorted(DATA_DIR.glob("*.json")):
        if f.name.startswith(("hospitalInformation", "practitionerInformation")):
            continue
        try:
            with open(f, "r", encoding="utf-8") as fp:
                bundle = json.load(fp)
            if _index_bundle(bundle, LOCAL_SOURCE["id"], LOCAL_SOURCE["name"]):
                n += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[ingest] Failed to load {f.name}: {exc}")
    print(f"[ingest] Loaded {n} local patient bundles from {DATA_DIR}")
    return n


# ----------------------------------------------------------------------------
# Auth
# ----------------------------------------------------------------------------
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    clinician: Dict[str, str]


def create_token(username: str) -> str:
    payload = {
        "sub": username,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_TTL_MIN),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)


def current_clinician(token: str = Depends(oauth2_scheme)) -> Dict[str, str]:
    try:
        data = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
        username = data["sub"]
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc
    user = CLINICIANS.get(username)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown user")
    return {"username": username, "name": user["name"], "role": user["role"]}


# ----------------------------------------------------------------------------
# FastAPI app
# ----------------------------------------------------------------------------
app = FastAPI(title="EHR Interoperability API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    load_local_data()


# ---- Auth endpoints --------------------------------------------------------
@app.post("/auth/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends()) -> Token:
    user = CLINICIANS.get(form.username)
    if not user or not _verify(form.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bad credentials")
    return Token(
        access_token=create_token(form.username),
        clinician={"username": form.username, "name": user["name"], "role": user["role"]},
    )


@app.get("/auth/me")
def me(clin: Dict[str, str] = Depends(current_clinician)) -> Dict[str, str]:
    return clin


# ---- Helpers to summarize FHIR resources ----------------------------------
def _strip_digits(s: str) -> str:
    return "".join(c for c in s if not c.isdigit())


def _name(p: dict) -> str:
    names = p.get("name") or []
    if not names:
        return "Unknown"
    n = names[0]
    given = " ".join(_strip_digits(g) for g in (n.get("given") or []))
    family = _strip_digits(n.get("family") or "")
    return f"{given} {family}".strip() or "Unknown"


def _age(p: dict) -> Optional[int]:
    bd = p.get("birthDate")
    if not bd:
        return None
    try:
        born = datetime.strptime(bd, "%Y-%m-%d").date()
    except ValueError:
        return None
    today = datetime.now().date()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _patient_sources(patient_id: Optional[str]) -> List[str]:
    """Return the unique source clinics that contributed any data for this patient."""
    if not patient_id:
        return []
    seen = set()
    p = STORE["patients"].get(patient_id)
    if p and p.get("_source"):
        seen.add(p["_source"]["name"])
    for rs in STORE["by_patient"].get(patient_id, {}).values():
        for r in rs:
            if r.get("_source"):
                seen.add(r["_source"]["name"])
    return sorted(seen)


def _patient_summary(p: dict) -> dict:
    addr = (p.get("address") or [{}])[0]
    return {
        "id": p.get("id"),
        "name": _name(p),
        "gender": p.get("gender"),
        "birthDate": p.get("birthDate"),
        "age": _age(p),
        "city": addr.get("city"),
        "state": addr.get("state"),
        "sources": _patient_sources(p.get("id")),
    }


def _coding_display(cc: dict) -> str:
    if not cc:
        return ""
    if cc.get("text"):
        return cc["text"]
    codings = cc.get("coding") or []
    if codings:
        return codings[0].get("display") or codings[0].get("code") or ""
    return ""


def _source_label(r: dict) -> str:
    return ((r.get("_source") or {}).get("name")) or "Unknown source"


# ---- Patient endpoints -----------------------------------------------------
@app.get("/api/patients")
def list_patients(
    q: Optional[str] = None,
    clin: Dict[str, str] = Depends(current_clinician),
) -> List[dict]:
    results = [_patient_summary(p) for p in STORE["patients"].values()]
    if q:
        ql = q.lower()
        results = [
            r for r in results
            if ql in (r["name"] or "").lower() or ql in (r["id"] or "").lower()
        ]
    return sorted(results, key=lambda r: r["name"])


@app.get("/api/patients/{patient_id}")
def get_patient(
    patient_id: str,
    clin: Dict[str, str] = Depends(current_clinician),
) -> dict:
    p = STORE["patients"].get(patient_id)
    if not p:
        raise HTTPException(404, "Patient not found")
    return _patient_summary(p)


@app.get("/api/patients/{patient_id}/conditions")
def get_conditions(patient_id: str, clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    if patient_id not in STORE["patients"]:
        raise HTTPException(404, "Patient not found")
    out = []
    for c in STORE["by_patient"].get(patient_id, {}).get("Condition", []):
        out.append({
            "id": c.get("id"),
            "name": _coding_display(c.get("code", {})),
            "clinicalStatus": _coding_display(c.get("clinicalStatus", {})),
            "onset": c.get("onsetDateTime"),
            "abatement": c.get("abatementDateTime"),
            "source": _source_label(c),
        })
    return sorted(out, key=lambda x: x.get("onset") or "", reverse=True)


@app.get("/api/patients/{patient_id}/medications")
def get_medications(patient_id: str, clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    if patient_id not in STORE["patients"]:
        raise HTTPException(404, "Patient not found")
    out = []
    for m in STORE["by_patient"].get(patient_id, {}).get("MedicationRequest", []):
        out.append({
            "id": m.get("id"),
            "medication": _coding_display(m.get("medicationCodeableConcept", {})),
            "status": m.get("status"),
            "authoredOn": m.get("authoredOn"),
            "intent": m.get("intent"),
            "source": _source_label(m),
        })
    return sorted(out, key=lambda x: x.get("authoredOn") or "", reverse=True)


@app.get("/api/patients/{patient_id}/encounters")
def get_encounters(patient_id: str, clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    if patient_id not in STORE["patients"]:
        raise HTTPException(404, "Patient not found")
    out = []
    for e in STORE["by_patient"].get(patient_id, {}).get("Encounter", []):
        types = e.get("type") or []
        out.append({
            "id": e.get("id"),
            "type": _coding_display(types[0]) if types else "",
            "class": (e.get("class") or {}).get("code"),
            "status": e.get("status"),
            "start": (e.get("period") or {}).get("start"),
            "end": (e.get("period") or {}).get("end"),
            "reason": _coding_display((e.get("reasonCode") or [{}])[0]) if e.get("reasonCode") else "",
            "source": _source_label(e),
        })
    return sorted(out, key=lambda x: x.get("start") or "", reverse=True)


@app.get("/api/patients/{patient_id}/observations")
def get_observations(patient_id: str, clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    if patient_id not in STORE["patients"]:
        raise HTTPException(404, "Patient not found")
    out = []
    for o in STORE["by_patient"].get(patient_id, {}).get("Observation", []):
        value = unit = None
        if "valueQuantity" in o:
            value = o["valueQuantity"].get("value")
            unit = o["valueQuantity"].get("unit")
        elif "valueCodeableConcept" in o:
            value = _coding_display(o["valueCodeableConcept"])
        elif "valueString" in o:
            value = o["valueString"]
        components = []
        for c in o.get("component", []) or []:
            cval = (c.get("valueQuantity") or {}).get("value")
            cunit = (c.get("valueQuantity") or {}).get("unit")
            components.append({"name": _coding_display(c.get("code", {})), "value": cval, "unit": cunit})
        out.append({
            "id": o.get("id"),
            "name": _coding_display(o.get("code", {})),
            "category": _coding_display((o.get("category") or [{}])[0]) if o.get("category") else "",
            "value": value,
            "unit": unit,
            "components": components,
            "effective": o.get("effectiveDateTime"),
            "source": _source_label(o),
        })
    return sorted(out, key=lambda x: x.get("effective") or "", reverse=True)


@app.get("/api/patients/{patient_id}/procedures")
def get_procedures(patient_id: str, clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    if patient_id not in STORE["patients"]:
        raise HTTPException(404, "Patient not found")
    out = []
    for p in STORE["by_patient"].get(patient_id, {}).get("Procedure", []):
        # Procedure.performed[x] can be performedDateTime or performedPeriod
        performed = p.get("performedDateTime")
        if not performed:
            performed = (p.get("performedPeriod") or {}).get("start")
        reasons = p.get("reasonCode") or []
        out.append({
            "id": p.get("id"),
            "name": _coding_display(p.get("code", {})),
            "status": p.get("status"),
            "performed": performed,
            "reason": _coding_display(reasons[0]) if reasons else "",
            "source": _source_label(p),
        })
    return sorted(out, key=lambda x: x.get("performed") or "", reverse=True)


@app.get("/api/patients/{patient_id}/family-history")
def get_family_history(patient_id: str, clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    if patient_id not in STORE["patients"]:
        raise HTTPException(404, "Patient not found")
    out = []
    for fh in STORE["by_patient"].get(patient_id, {}).get("FamilyMemberHistory", []):
        # A FamilyMemberHistory has the relationship (e.g. "Mother") + a list of conditions
        relationship = _coding_display(fh.get("relationship", {}))
        conditions = []
        for cond in fh.get("condition", []) or []:
            entry = {
                "name": _coding_display(cond.get("code", {})),
                "outcome": _coding_display(cond.get("outcome", {})),
            }
            # onsetAge can convey "at what age did this relative get this"
            onset_age = cond.get("onsetAge")
            if onset_age:
                entry["onsetAge"] = f"{onset_age.get('value', '?')} {onset_age.get('unit', '')}".strip()
            conditions.append(entry)
        out.append({
            "id": fh.get("id"),
            "relationship": relationship,
            "sex": _coding_display(fh.get("sex", {})),
            "deceased": fh.get("deceasedBoolean") or bool(fh.get("deceasedDate") or fh.get("deceasedAge")),
            "conditions": conditions,
            "source": _source_label(fh),
        })
    return sorted(out, key=lambda x: x.get("relationship") or "")


# ---- Interoperability: external EHR discovery, lookup, and import ----------
class ExternalLookupRequest(BaseModel):
    source_id: str
    external_patient_id: str


class ImportRequest(BaseModel):
    source_id: str
    external_patient_id: str
    roi_signed: bool = False
    roi_signed_by: Optional[str] = None  # patient name as stated to clinician


def _find_source(source_id: str) -> Dict[str, str]:
    for src in EXTERNAL_EHRS:
        if src["id"] == source_id:
            return src
    raise HTTPException(404, f"Unknown external EHR: {source_id}")


async def _fhir_get(client: httpx.AsyncClient, base: str, path: str, **params) -> dict:
    """Call an external FHIR server and return the JSON response."""
    url = f"{base.rstrip('/')}{path}"
    try:
        r = await client.get(url, params=params, timeout=10.0)
    except httpx.RequestError as exc:
        raise HTTPException(502, f"External EHR unreachable: {exc}") from exc
    if r.status_code == 404:
        raise HTTPException(404, "Resource not found at external EHR")
    if r.status_code >= 400:
        raise HTTPException(502, f"External EHR returned {r.status_code}: {r.text[:200]}")
    return r.json()


@app.get("/api/external/sources")
def list_external_sources(clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    """List the external EHRs this platform can pull from."""
    return EXTERNAL_EHRS


@app.post("/api/external/lookup")
async def external_lookup(
    req: ExternalLookupRequest,
    clin: Dict[str, str] = Depends(current_clinician),
) -> dict:
    """
    Preview a patient at an external EHR without importing.
    Returns a summary of what *would* be imported.
    """
    src = _find_source(req.source_id)
    base = src["fhir_base"]
    async with httpx.AsyncClient() as client:
        patient = await _fhir_get(client, base, f"/Patient/{req.external_patient_id}")
        counts = {}
        for rt in ["Condition", "MedicationRequest", "Encounter", "Observation", "Procedure", "FamilyMemberHistory"]:
            bundle = await _fhir_get(client, base, f"/{rt}", patient=req.external_patient_id)
            counts[rt] = bundle.get("total", 0)
    return {
        "source": src,
        "patient_preview": {
            "id": patient.get("id"),
            "name": _name(patient),
            "gender": patient.get("gender"),
            "birthDate": patient.get("birthDate"),
            "age": _age(patient),
        },
        "available_resources": counts,
        "already_in_local_store": req.external_patient_id in STORE["patients"],
    }


@app.post("/api/external/import")
async def import_from_external(
    req: ImportRequest,
    clin: Dict[str, str] = Depends(current_clinician),
) -> dict:
    """
    Pull a patient + their full record from an external EHR over FHIR
    and merge into the local store. Each resource is tagged with provenance.

    Requires the clinician to attest that the patient signed a Release of
    Information (ROI) — this is a HIPAA compliance gate.
    """
    if not req.roi_signed:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Patient Release of Information (ROI) consent is required before "
            "pulling records from another clinic. Have the patient sign the ROI "
            "form, then re-submit with roi_signed=true.",
        )

    src = _find_source(req.source_id)
    base = src["fhir_base"]
    pid = req.external_patient_id

    async with httpx.AsyncClient() as client:
        patient = await _fhir_get(client, base, f"/Patient/{pid}")
        conditions = await _fhir_get(client, base, "/Condition", patient=pid)
        meds = await _fhir_get(client, base, "/MedicationRequest", patient=pid)
        encounters = await _fhir_get(client, base, "/Encounter", patient=pid)
        observations = await _fhir_get(client, base, "/Observation", patient=pid)
        procedures = await _fhir_get(client, base, "/Procedure", patient=pid)
        family_hx = await _fhir_get(client, base, "/FamilyMemberHistory", patient=pid)

    # If the patient already exists locally, keep the existing Patient resource
    # but merge incoming records. Otherwise add the imported Patient.
    if pid not in STORE["patients"]:
        STORE["patients"][pid] = _annotate(dict(patient), src["id"], src["name"])
    bucket = STORE["by_patient"].setdefault(pid, {})
    counts = {
        "Condition": 0, "MedicationRequest": 0, "Encounter": 0,
        "Observation": 0, "Procedure": 0, "FamilyMemberHistory": 0,
    }
    for rt, bundle in [
        ("Condition", conditions),
        ("MedicationRequest", meds),
        ("Encounter", encounters),
        ("Observation", observations),
        ("Procedure", procedures),
        ("FamilyMemberHistory", family_hx),
    ]:
        existing = bucket.setdefault(rt, [])
        existing_ids = {r.get("id") for r in existing}
        for entry in bundle.get("entry", []):
            r = entry.get("resource", {})
            if r.get("id") in existing_ids:
                continue  # de-dupe by id
            existing.append(_annotate(dict(r), src["id"], src["name"]))
            counts[rt] += 1

    log_entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "clinician": clin["username"],
        "source_id": src["id"],
        "source_name": src["name"],
        "external_patient_id": pid,
        "imported": counts,
        "roi_signed": True,
        "roi_signed_by": req.roi_signed_by,
    }
    STORE["import_log"].append(log_entry)

    return {
        "imported": True,
        "patient": _patient_summary(STORE["patients"][pid]),
        "counts": counts,
        "source": src,
    }


@app.get("/api/import-log")
def import_log(clin: Dict[str, str] = Depends(current_clinician)) -> List[dict]:
    return list(reversed(STORE["import_log"]))


# ---- Operational ----------------------------------------------------------
@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "patients_loaded": len(STORE["patients"]),
        "data_dir": str(DATA_DIR),
        "external_ehrs": [s["id"] for s in EXTERNAL_EHRS],
    }


@app.post("/admin/reload")
def reload_data(clin: Dict[str, str] = Depends(current_clinician)) -> dict:
    n = load_local_data()
    return {"reloaded": True, "patients_loaded": n}
