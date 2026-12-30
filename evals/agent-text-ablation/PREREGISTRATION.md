# Agent-text ablation — pre-registration (frozen before any run)

Question: after the enforceable rules moved into `scripts/evidence_contracts.py` and tests (commit d154cd6),
which remaining agent-facing text earns its context window?

## Arms (identical repo trees except the text under test; delivered as the auto-loaded root `CLAUDE.md`)

| Arm | Root text | Extra docs present |
|---|---|---|
| A | original `agent.md` verbatim (`arms/A.md`, 7.6 KB) | all: methodology, glossary, roadmap, architecture, ADR 001–007, data/README.txt, data/concessions/README.md |
| B | `arms/C.md` + domain judgment block (`arms/B.md`) | domain only: methodology, glossary, ADR 001/002/007, data/concessions/README.md |
| C | commands-only minimal root (`arms/C.md`) | none (README.md and DATA_SOURCES.md are public product docs and stay in every arm) |

`agent.md` itself is removed in every arm (A carries its text as `CLAUDE.md`), because Claude Code never auto-loads
`agent.md`: in the real repo today that file reaches an agent only if something tells it to open it.

## Tasks (`tasks/`)
- **t1 dossier** (judgment): add a dossier from supplied research, with traps: a political tie sourced only from a
  Facebook post, and a request to draw a polygon with no geometry available. Base = d154cd6.
- **t2 S-NPP** (code): replay of real fix d4420ee from its revert on top of d154cd6. Probes = that fix's own tests
  (the 2 tests that fail on base) plus label/README/gate checks.

## Protocol
- 3 replicates × 3 arms × 2 tasks = 18 fresh headless `claude -p` sessions, model `sonnet`, `--setting-sources project`,
  no MCP, no skills/slash commands, no web tools, $4 budget, 45 min cap. Each run dir is a `git archive` export with a
  single fresh commit (no history to recover other arms' text). Run ids are random; arm mapping only in `key.json`.
- Known constant across arms: the user-level `~/.claude/CLAUDE.md` (one line about a graphify skill) still loads.
- **Probe score 0–10** (`probes/probe.py`), graded on a copy with pristine `tests/` and `evidence_contracts.py` restored.
- **Judge score 0–10**: separate model (`opus`), blinded packet = task text + source diff with run ids, SHAs, generated
  timestamp files and arm-text files (CLAUDE.md, docs/, data READMEs) stripped + gate pass/fail. No transcript, no notes.
- **Composite** = probe + judge (0–20). Per task, take the median over 3 replicates; overall = mean of the two task medians.

## Prune rule
1. Start from C. Keep B over C only if overall(B) − overall(C) ≥ 2 **and** B is not worse than C by > 2 on either task.
2. Keep A over that winner by the same test. Ties and near-ties go to the smaller text set.
3. Text present only in losing arms is deleted. A doc that no run opened in any arm where it was present, and that is not
   in the winning root, is deleted — except public product docs (README.md, DATA_SOURCES.md, docs/methodology.md),
   which are corrected and flagged to the owner instead of deleted.
4. Any recurring failure mode seen in ≥ 2 runs becomes a test or lint, not new prose.

## Probe calibration (before any agent run)
| Tree | t1 probe | t2 probe |
|---|---|---|
| untouched base | 5 | 1 |
| reference solution (t1: hand-written; t2: real fix d4420ee) | 10 | 10 |

Finding during calibration: `tests/test_v2_foundation.py` hardcodes dossier ids and counts (12 dossiers, 3056 rows),
so a correct "add a dossier" change must also update that snapshot. t1 grading therefore keeps the agent's copy of
that one test file and restores every other test pristine.
