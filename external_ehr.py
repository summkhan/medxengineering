"""
External FHIR R4 mock server — simulates an external clinic's EHR system
that exposes patient records over a standards-compliant FHIR API.

This is what the interoperability layer pulls FROM when a patient
arrives at a new clinic and asks for their records to be synced.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

DATA_DIR = Path(os.getenv("EXTERNAL_FHIR_DATA", "../synthea-data/clinic-a/fhir")).resolve()
SOURCE_NAME = os.getenv("EXTERNAL_SOURCE_NAME", "Clinic A — Sunset Medical Center")
SOURCE_ID = os.getenv("EXTERNAL_SOURCE_ID", "clinic-a")

# Resource-type -> patient-id -> list of resources
INDEX: Dict[str, Dict[str, List[dict]]] = {}
PATIENTS: Dict[str, dict] = {}


def _patient_id_from_ref(ref: Optional[str]) -> Optional[str]:
    if not ref:
        return None
    # "Patient/abc-123" or "urn:uuid:abc-123"
    if ref.startswith("Patient/"):
        return ref.split("/", 1)[1]
    if ref.startswith("urn:uuid:"):
        return ref.split(":", 2)[2]
    return ref


def load_data() -> int:
    INDEX.clear()
    PATIENTS.clear()
    if not DATA_DIR.exists():
        print(f"[{SOURCE_ID}] Data directory not found: {DATA_DIR}")
        return 0
    n = 0
    for f in sorted(DATA_DIR.glob("*.json")):
        if f.name.startswith(("hospitalInformation", "practitionerInformation")):
            continue
        try:
            with open(f, "r", encoding="utf-8") as fp:
                bundle = json.load(fp)
        except Exception as exc:  # noqa: BLE001
            print(f"[{SOURCE_ID}] Failed to load {f.name}: {exc}")
            continue
        # First pass: find patient
        patient_id = None
        for e in bundle.get("entry", []):
            r = e.get("resource", {})
            if r.get("resourceType") == "Patient":
                patient_id = r.get("id")
                PATIENTS[patient_id] = r
                break
        if not patient_id:
            continue
        n += 1
        # Second pass: index other resources by patient
        for e in bundle.get("entry", []):
            r = e.get("resource", {})
            rt = r.get("resourceType")
            if not rt or rt == "Patient":
                continue
            # Determine subject reference
            subj = (r.get("subject") or r.get("patient") or {}).get("reference")
            ref_id = _patient_id_from_ref(subj) or patient_id
            INDEX.setdefault(rt, {}).setdefault(ref_id, []).append(r)
    print(f"[{SOURCE_ID}] Loaded {n} patients from {DATA_DIR}")
    return n


app = FastAPI(title=f"External FHIR Mock — {SOURCE_NAME}", version="0.1.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.on_event("startup")
def _startup() -> None:
    load_data()


def _bundle(resources: List[dict]) -> dict:
    """Wrap a list of resources in a FHIR searchset Bundle."""
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": len(resources),
        "entry": [{"resource": r} for r in resources],
    }


@app.get("/metadata")
def metadata() -> dict:
    """Minimal FHIR CapabilityStatement so consumers can discover us."""
    return {
        "resourceType": "CapabilityStatement",
        "status": "active",
        "kind": "instance",
        "software": {"name": SOURCE_NAME},
        "fhirVersion": "4.0.1",
        "format": ["json"],
        "rest": [
            {
                "mode": "server",
                "resource": [
                    {"type": rt, "interaction": [{"code": "read"}, {"code": "search-type"}]}
                    for rt in ["Patient", "Condition", "MedicationRequest", "Encounter", "Observation", "Procedure", "FamilyMemberHistory"]
                ],
            }
        ],
    }


@app.get("/Patient")
def search_patient(
    _id: Optional[str] = Query(None, alias="_id"),
    identifier: Optional[str] = None,
    name: Optional[str] = None,
    family: Optional[str] = None,
) -> dict:
    """Search patients by id, identifier, or name."""
    results = list(PATIENTS.values())
    if _id:
        results = [p for p in results if p.get("id") == _id]
    if identifier:
        results = [
            p for p in results
            if any(i.get("value") == identifier for i in (p.get("identifier") or []))
        ]
    if name or family:
        needle = (name or family or "").lower()
        def _match(p: dict) -> bool:
            for n in p.get("name") or []:
                hay = " ".join((n.get("given") or []) + [n.get("family", "")]).lower()
                if needle in hay:
                    return True
            return False
        results = [p for p in results if _match(p)]
    return _bundle(results)


@app.get("/Patient/{patient_id}")
def read_patient(patient_id: str) -> dict:
    p = PATIENTS.get(patient_id)
    if not p:
        raise HTTPException(404, f"Patient/{patient_id} not found")
    return p


def _search_for_patient(rt: str, patient_id: str) -> dict:
    if patient_id not in PATIENTS:
        raise HTTPException(404, f"Patient/{patient_id} not found")
    items = INDEX.get(rt, {}).get(patient_id, [])
    return _bundle(items)


@app.get("/Condition")
def search_conditions(patient: str = Query(...)) -> dict:
    return _search_for_patient("Condition", patient)


@app.get("/MedicationRequest")
def search_medications(patient: str = Query(...)) -> dict:
    return _search_for_patient("MedicationRequest", patient)


@app.get("/Encounter")
def search_encounters(patient: str = Query(...)) -> dict:
    return _search_for_patient("Encounter", patient)


@app.get("/Observation")
def search_observations(patient: str = Query(...)) -> dict:
    return _search_for_patient("Observation", patient)


@app.get("/Procedure")
def search_procedures(patient: str = Query(...)) -> dict:
    return _search_for_patient("Procedure", patient)


@app.get("/FamilyMemberHistory")
def search_family_history(patient: str = Query(...)) -> dict:
    return _search_for_patient("FamilyMemberHistory", patient)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "source_id": SOURCE_ID,
        "source_name": SOURCE_NAME,
        "patients": len(PATIENTS),
        "data_dir": str(DATA_DIR),
    }
