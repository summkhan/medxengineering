# EHR Interoperability Platform — Local Demo

A fully local simulation of cross-clinic patient record sharing.
The demo runs **two simulated clinics** side by side and lets a clinician at
one clinic pull a patient's full history from the other over FHIR.

```
   Clinic A (external EHR)              Clinic B (your dashboard)
┌──────────────────────────┐  HTTP   ┌──────────────────────────┐
│ external_ehr.py          │◀────────│ app.py                   │
│ :8001                    │ FHIR R4 │ :8000                    │
│ Synthea bundles for A    │  pull   │ Synthea bundles for B    │
└──────────────────────────┘         │ + records imported from A│
                                     └──────────────────────────┘
                                              ▲
                                              │ JWT auth
                                     ┌────────┴─────────┐
                                     │ React dashboard  │
                                     │ :5173            │
                                     │ "+ Add patient"  │
                                     └──────────────────┘
```

When a clinician at Clinic B adds a patient by external ID, the platform:

1. Calls `GET /Patient/{id}` on Clinic A's FHIR server
2. **Gates the import behind a HIPAA Release of Information (ROI) consent attestation by the clinician** — no records are pulled until the patient signs the ROI form
3. Pulls every relevant FHIR resource: `Condition`, `MedicationRequest`, `Encounter`, `Observation`, `Procedure`, and `FamilyMemberHistory`
4. Merges the resources into Clinic B's local store, **tagging each one with the source clinic name and import timestamp** (provenance)
5. Logs the import (clinician + ROI signer + timestamp + counts) for audit

Every record in the dashboard then shows a colored chip indicating where it came from. This is the core promise of an interoperable health record.

---

## 1. Prerequisites

- Java 11+ (for Synthea — Java 17 or 21 works)
- Python 3.10+
- Node.js 18+

---

## 2. Generate synthetic patient data with Synthea

```bash
# from this project's root
git clone https://github.com/synthetichealth/synthea.git
cd synthea
./run_synthea -p 20
# If your default `java` doesn't have a compiler, use:
# JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 ./run_synthea -p 20
cd ..
```

Now **split the output across the two simulated clinics**. The whole point of the demo is that some patients exist only at Clinic A and need to be synced to Clinic B:

```bash
# Get a list of patient bundles (these have UUIDs in the filename;
# the hospital/practitioner info files start differently and are auto-skipped)
PATIENT_FILES=$(ls synthea/output/fhir/*.json | grep -v -E '(hospitalInformation|practitionerInformation)')

# Put first half at Clinic A, second half at Clinic B
echo "$PATIENT_FILES" | head -n 10 | xargs -I{} cp {} synthea-data/clinic-a/fhir/
echo "$PATIENT_FILES" | tail -n 10 | xargs -I{} cp {} synthea-data/clinic-b/fhir/
```

---

## 3. Start the external EHR (Clinic A)

In a terminal:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Clinic A on port 8001 (simulates an external clinic's FHIR server)
EXTERNAL_FHIR_DATA=../synthea-data/clinic-a/fhir \
  uvicorn external_ehr:app --port 8001
```

You should see: `[clinic-a] Loaded 10 patients from ...`. Test it directly — this is a real FHIR R4 server:

```bash
curl http://localhost:8001/Patient?name=Alice
```

---

## 4. Start the main API (Clinic B's interop hub)

In a **second terminal**:

```bash
cd backend
source .venv/bin/activate   # same venv

# Clinic B on port 8000 — loads its own patients AND knows how to pull from Clinic A
uvicorn app:app --port 8000 --reload
```

Health check:
```bash
curl http://localhost:8000/health
```

API docs (Swagger): http://localhost:8000/docs

---

## 5. Start the dashboard

In a **third terminal**:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign in:
- Username: `drsmith`  Password: `demo123`

---

## 6. Demo flow

1. **Sign in**. You see only Clinic B's patients on the dashboard. Each card shows a green "Clinic B" chip.

2. **Pick a patient ID from Clinic A**. From a separate terminal:
   ```bash
   curl -s 'http://localhost:8001/Patient' | python3 -c "
   import sys, json
   for e in json.load(sys.stdin)['entry']:
       p = e['resource']
       n = p['name'][0]
       print(p['id'], '-', n['given'][0], n['family'])
   "
   ```
   Copy any ID.

3. **Click "+ Add patient from another EHR"** at the top right.

4. **Select Clinic A** and paste the external patient ID. Click **Look up**. The dashboard previews what's available: name, age, and counts of conditions / medications / encounters / observations / procedures / family history entries.

5. **Sign the ROI**. A yellow consent box appears showing the patient's name. Type the patient's name as it appears on the form and tick the attestation checkbox. *Until this is done, the Import button is disabled* — this is the HIPAA gate. (The API also enforces this independently: a `POST /api/external/import` without `roi_signed: true` returns 403.)

6. **Click Import patient**. The dashboard pulls everything over FHIR from Clinic A, merges it locally, and routes you to the patient's chart.

7. **Open the patient view**. Six tabs now: Conditions, Medications, Encounters, Observations, **Procedures**, and **Family History**. Every record table has a **Source** column with a chip showing where the data originated. The family-history tab shows relatives grouped (Mother, Father, …) with their conditions and onset ages.

8. **Show the audit log** at http://localhost:8000/docs → `GET /api/import-log`. Every import is logged with clinician, timestamp, source, patient ID, ROI signer name, and record counts — the kind of trail required for HIPAA / 21st Century Cures Act compliance.

---

## 7. Endpoints

### Main API (`:8000`)

| Method | Path                                    | Purpose                            |
| ------ | --------------------------------------- | ---------------------------------- |
| POST   | `/auth/login`                           | OAuth2 password → JWT              |
| GET    | `/auth/me`                              | Current clinician                  |
| GET    | `/api/patients`                         | List local patients                |
| GET    | `/api/patients/{id}/conditions`         | Conditions                         |
| GET    | `/api/patients/{id}/medications`        | Medications                        |
| GET    | `/api/patients/{id}/encounters`         | Encounters                         |
| GET    | `/api/patients/{id}/observations`       | Observations (incl. vitals)        |
| GET    | `/api/patients/{id}/procedures`         | Procedures                         |
| GET    | `/api/patients/{id}/family-history`     | Family member history              |
| GET    | `/api/external/sources`                 | List known external EHRs           |
| POST   | `/api/external/lookup`                  | Preview a patient at an external EHR |
| POST   | `/api/external/import`                  | Pull + merge (requires `roi_signed: true`) |
| GET    | `/api/import-log`                       | Audit trail (incl. ROI signer)     |

### External EHR (`:8001`) — standards-compliant FHIR R4

| Method | Path                                  | Purpose                       |
| ------ | ------------------------------------- | ----------------------------- |
| GET    | `/metadata`                           | FHIR CapabilityStatement      |
| GET    | `/Patient`                            | Search patients               |
| GET    | `/Patient/{id}`                       | Read a Patient                |
| GET    | `/Condition?patient={id}`             | Conditions                    |
| GET    | `/MedicationRequest?patient={id}`     | Medication requests           |
| GET    | `/Encounter?patient={id}`             | Encounters                    |
| GET    | `/Observation?patient={id}`           | Observations                  |
| GET    | `/Procedure?patient={id}`             | Procedures                    |
| GET    | `/FamilyMemberHistory?patient={id}`   | Family history                |

---

## 8. Project layout

```
ehr-interop/
├── README.md
├── backend/
│   ├── app.py                  # Main interop hub for Clinic B (:8000)
│   ├── external_ehr.py         # FHIR R4 mock for Clinic A (:8001)
│   └── requirements.txt
├── frontend/
│   ├── package.json
│   ├── vite.config.js
│   ├── index.html
│   └── src/
│       ├── main.jsx
│       ├── App.jsx
│       ├── api.js              # Fetch wrapper with JWT
│       ├── styles.css
│       └── pages/
│           ├── Login.jsx
│           ├── PatientList.jsx     # Lists patients + source chips
│           ├── PatientDetail.jsx   # Tabs with source column per row
│           └── ImportPatient.jsx   # NEW: cross-EHR sync flow
└── synthea-data/
    ├── README.md
    ├── clinic-a/fhir/          # External clinic's bundles
    └── clinic-b/fhir/          # This clinic's own bundles
```

---

## 9. Notes & extensions

- **Adding more clinics**: edit `EXTERNAL_EHRS` in `backend/app.py` and run another `external_ehr.py` instance on a different port pointed at a different data folder. The dashboard's "Source EHR" dropdown will pick them up automatically.
- **Real FHIR**: swap `external_ehr.py` for a real **HAPI FHIR** Docker container (`hapiproject/hapi`). Point `EXTERNAL_EHR_A_URL` at it. The import flow in `app.py` is already standards-compliant FHIR R4.
- **SMART on FHIR**: the current auth is local username/password. For a real demo, swap to SMART app launch / OAuth2 against the external EHR before each pull.
- **Persistence**: the local store is in-memory; restart loses imports. Swap `STORE` for a SQLite or a real FHIR server to persist.
- **Patient matching**: this demo uses exact-ID match. Real systems also need probabilistic patient matching (name + DOB + SSN/identifier) to handle cases where the same patient has different IDs at each clinic.
