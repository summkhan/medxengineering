# Synthea data folders

This demo simulates **two separate EHR systems** by splitting Synthea-generated
patient bundles across two folders:

- `clinic-a/fhir/` — Patients whose records live at the EXTERNAL clinic (served by `external_ehr.py` on :8001)
- `clinic-b/fhir/` — Patients whose records live at THIS clinic (served by `app.py` on :8000)

To demonstrate cross-clinic record sync:

1. Generate Synthea bundles (see top-level README).
2. Put roughly half in `clinic-a/fhir/` and half in `clinic-b/fhir/` — these will appear
   as patients of two different clinics that don't yet share data.
3. In the dashboard, click **"+ Add patient from another EHR"**, pick **Clinic A**, and paste a
   patient ID from one of the bundles in `clinic-a/fhir/`. Their full record will sync over,
   tagged with provenance ("from Clinic A").
