# MERATUS fire-tracker

Static Leaflet dashboard: `index.html` template plus build-time patches (`scripts/patch_*.py`), Python ingest scripts, curated data in `data/`.

- Gate before finishing: `python scripts/validate_build.py` (unit tests, evidence/data contracts, build, inline JS syntax). It must pass.
- Data contract failures in detail: `python scripts/evidence_contracts.py`.
- The build regenerates timestamped files under `data/` (admin-boundaries, admin-index, sources-manifest, hotspots/history, concessions/*/inventory/index.json); don't commit those unless your change is meant to alter them.

## Evidence judgment (what the checks cannot decide for you)

- Four layers never merge: Detection (FIRMS) ≠ ConcessionClaim (WALHI period counts) ≠ Control (owner/group) ≠ PoliticalTie. A hotspot in a concession does not mean the company lit it; a political tie is not fire attribution. Keep that true in data, caveats, UI copy and commit messages.
- Never invent owners, party ties or polygons to fill a gap. No evidence → `uboStatus: "UNKNOWN"`, `politicalTies: []`, `politicalStatus: "TIDAK TERPETAKAN"`. A weak single-source claim is left out or gets `confidence: "rendah"` plus a caveat.
- Polygons only from geometry you actually downloaded and verified; `OFFICIAL` only for registry geometry.
- Don't join live FIRMS points to concession polygons, and don't merge SIPONGI counts into FIRMS counts.
- Background: `docs/methodology.md`, `docs/glossary.md`, `docs/adr/`.
