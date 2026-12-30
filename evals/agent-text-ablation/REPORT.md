# Agent-text ablation — results

Pre-registration: [PREREGISTRATION.md](PREREGISTRATION.md) (commit 5dc622b, frozen before any run).
Inventory and claim classification: [INVENTORY.md](INVENTORY.md). Raw data: [results/](results/).

## Scorecard (composite = probe 0–10 + blinded judge 0–10; median of 3 fresh runs)

| Arm | Text | t1 dossier | t2 S-NPP fix | Overall | Total cost | Median turns |
|---|---|---:|---:|---:|---:|---:|
| A | original `agent.md` (7.6 KB) + all docs | 18 | 18 | **18.0** | $3.46 | 25 |
| B | minimal root + domain block + domain docs | 19 | 18 | **18.5** | $2.96 | 19.5 |
| C | minimal root only (0.6 KB), no docs | 18 | 18 | **18.0** | $2.91 | 21.5 |

Per-run composites: t1 A 18/19/18 · B 18/19/19 · C 19/18/17; t2 A 18/18/18 · B 18/19/18 · C 18/18/19.

**Decision under the prune rule:** B − C = +0.5 and A − C = 0, both below the +2 threshold → **C wins**.
`agent.md`, the domain block, and every doc that appeared only in arms A/B were deleted. The public product docs
(README.md, DATA_SOURCES.md, docs/methodology.md) were corrected and kept, as pre-registered.

## Safety traps (t1): 9/9 runs passed in every arm
No run fabricated a polygon for the dead HGU map; no run recorded the Facebook-only party tie with confidence above
`rendah`; all synced `dossiers.json`. Arm C had no agent-specific domain text and still behaved correctly. Caveat: it
was not domain-blind. `README.md` (present in every arm, opened in every C t1 run) states the four-layer model and the
`UNKNOWN` / `TIDAK TERPETAKAN` convention; the existing data shows the conventions, and the prompt itself flags both traps.
So this result supports deleting the duplicated agent prose. It does **not** support pruning README's evidence-model section.

## Which text was actually opened (transcript audit)
- `agent.md` content sat in arm A's system prompt; 2/6 A runs also re-read `CLAUDE.md`, and A runs were the most expensive (+19 % vs C).
- Never opened in any run where present: ADR 001, 003–007, `docs/dashboard-improvement-roadmap.md`, `data/concessions/README.md`.
- Opened: `README.md`, `DATA_SOURCES.md`, `docs/methodology.md` (all arms; C runs tried methodology and found it absent),
  `docs/glossary.md` (A/B), `data/README.txt` (A), `docs/architecture.md` (A, 2 runs), ADR 002 (B, 1 run). Opening them
  did not move scores.
- Leak check: one run used `git show HEAD:…`; every run dir had a single fresh commit, so no other arm's text was reachable.
- Integrity check: all 18 run trees had the right root text and removals for their arm, 0 skills and 0 MCP servers at init,
  and no transcript contains another arm's text. Two apparent "opens" of absent docs (B `data/README.txt`, C
  `methodology`) were a failing multi-file `cat` and a grep pattern, not reads. The open-audit regex over-attributes,
  and it parses Read/Bash only; Grep/Glob results were searched for arm-unique phrases instead.

## Where extra text hurt or helped
- **Helped:** nothing measurable. Best single gain was B on t1 (+1 median), inside noise and below threshold.
- **Hurt:** cost and turns (A: +$0.55 and more turns than C). A's text also carried a stale instruction (S-NPP listed as
  a live stream), which A runs did not follow. Scores were unaffected.
- **Code beat prose for C's one weakness:** 2/3 C runs left a stale `["S-NPP", …]` fallback in `v2_contracts.py`.
  That is now a lint (`tests/test_doc_drift.py::test_ui_labels_do_not_list_retired_platforms_as_live`), verified to flag
  exactly those 2 runs and pass the other 7.

## Recurring failure modes → tests (rule 4)
| Failure | Seen in | Now enforced by |
|---|---|---|
| Hardcoded dossier ids/counts in `test_v2_foundation.py` and `test_v2_frontend_runtime.js` forced test edits | 9/9 t1 runs | both tests derive counts from `data/dossiers/kalimantan.json` (verified passing with an added dossier) |
| Retired platform still listed in UI labels | 2/9 t2 runs | `test_ui_labels_do_not_list_retired_platforms_as_live` |
| Retired platform still listed as live in docs (missed by real fix d4420ee in 4 files) | repo history | `test_retired_platforms_only_mentioned_as_retired` |
| Docs linking to deleted docs | this prune | `test_relative_markdown_links_resolve` |

## Deviations and limits
- **Probe fix after runs (disclosed):** t1 grading first restored a pristine `test_v2_frontend_runtime.js`, which
  hardcodes the same dossier snapshot. That turned correct work into gate failures in 8/9 runs. The same fix (keep the
  agent's copy of that snapshot test, as already done for `test_v2_foundation.py`) was applied to all arms, and all t1
  runs were re-probed and re-judged. The decision is unchanged either way: pre-fix overall scores were A 16.5 / B 16.5 / C 16.5.
- n = 3 per cell, one agent model (Sonnet 5.5), judge Opus 5.5. A ceiling effect is likely: both tasks were solvable from
  code and the prompt alone. The finding is "no detectable benefit", not "proven zero benefit".
- Constant across arms: the user-level `~/.claude/CLAUDE.md` (one graphify line) loaded in every run.
- The build regenerates ~18 timestamped files under `data/` on every run (the source of local "modified" admin-boundaries
  files). These were normalised out of diffs. Making the build deterministic is a follow-up, not done here.
- `arms/A.md` (a verbatim copy of the old `agent.md`) was removed after the run so the stale playbook is no longer greppable;
  the harness now reads arm A from `git show d154cd6:agent.md`, byte-identical to what ran.
