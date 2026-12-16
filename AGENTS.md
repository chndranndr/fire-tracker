# MERATUS fire-tracker

Static Leaflet dashboard: `index.html` template plus build-time patches (`scripts/patch_*.py`), Python ingest scripts, curated data in `data/`.

- Gate before finishing: `python scripts/validate_build.py` (unit tests, evidence/data contracts, build, inline JS syntax). It must pass.
- Data contract failures in detail: `python scripts/evidence_contracts.py`.
- The build regenerates timestamped files under `data/` (admin-boundaries, admin-index, sources-manifest, hotspots/history, concessions/*/inventory/index.json); don't commit those unless your change is meant to alter them.
