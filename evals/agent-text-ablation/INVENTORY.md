# Agent-facing text inventory (at d154cd6, before pruning)

No skills, no `.cursor/` rules, no `.claude/` directory, no `CLAUDE.md` and no `AGENTS.md` exist in this repo.
The only agent instruction file is `agent.md`, a name no agent auto-loads (Claude Code reads `CLAUDE.md`,
Codex and others read `AGENTS.md`). Before this audit, an agent saw it only if a human pasted its "prompt starter".

Legend: **R** restates code/types/data (delete) · **E** mechanically enforceable (now code; delete prose) ·
**J** irreducible judgment (keep only if concise and the ablation shows it earns its place) · **S** stale/false today.

| File | Bytes | R | E | J | S | Notes |
|---|---:|---|---|---|---|---|
| `agent.md` | 7,623 | required-reading list, editable-file table, FIRMS pipeline steps 1–7, concession steps, local verify commands | sourced ties, confidence enum, UNKNOWN/TIDAK TERPETAKAN, Kiani caveat, boundary dossierId/quality/source/WGS84, no dummy box, dossiers.json mirror, JSON validity, shard/manifest consistency, no npm, no Google Maps, no hourly shard commits to main | four layers never merge; don't invent owners/ties/polygons; don't join live FIRMS × concessions; don't merge SIPONGI with FIRMS; report what stayed UNKNOWN | S-NPP listed as live (line 56); `data/firms.json` table rows describe legacy files | 26 rules → 14 now executable, ~5 judgment lines remain |
| `data/README.txt` | 5,587 | field lists for firms.json, dossiers.json, boundaries.geojson, admin-index, sources-manifest, history.json | boundary property contract, land-holding rules (no walhiHotspots, geometryIncluded) | land-holding control semantics (commissioner ≠ owner, minority ≠ control) | "bbox Kalimantan" filter (now national), S-NPP source list | schema prose duplicated by `evidence_contracts.py` + `v2_contracts.py` |
| `docs/architecture.md` | 2,026 | entire file duplicates README diagram + component table | — | — | — | pure duplicate |
| `docs/dashboard-improvement-roadmap.md` | 18,924 | — | — | — | P0/P1 items shipped in v2 (#10–#19); lists S-NPP live | planning artifact, superseded |
| `docs/adr/003-single-html.md` | 1,290 | — | — | — | marked Superseded | history only |
| `docs/adr/004`, `005`, `006` | 2,750 | sharding layout, patch order, publication flow (all in `build_dashboard.py`, `firms-nrt.yml`) | 005 patch order = `build_patched_html`; 006 = workflow push test | decision rationale | 005 says 3 patches (now 6) | |
| `docs/adr/001`, `002`, `007` | 3,479 | — | tie/source requirements | evidence-layer + framing + dossier/inventory separation rationale | — | domain decisions |
| `docs/glossary.md` | 2,616 | — | — | domain vocabulary (HGU, PBPH, UBO, ConcessionClaim) | — | |
| `docs/methodology.md` | 19,483 | pipeline steps, publication model, replication commands | — | collection method, what is *not* claimed | "ketiga platform", "Tiga platform" | public transparency doc linked from README / live site |
| `data/concessions/README.md` | 3,141 | layout tree, region list | — | inventory ≠ dossier, GFW ≠ cadastral | — | |
| `README.md` | 6,236 | pipeline summary | — | evidence model summary | "three frontend patches" | public product doc |
| `DATA_SOURCES.md` | 5,766 | — | — | licensing / terms per dataset | S-NPP listed live | public licensing doc |

Enforcement added in d154cd6: `scripts/evidence_contracts.py` + `tests/test_evidence_contracts.py` (15 tests, each
rule proven to fire on a mutated fixture). Doc drift: `tests/test_doc_drift.py`.
