#!/usr/bin/env python3
"""Blinded ablation harness: prepare arms, run fresh headless agents, probe, judge, report.

Usage (from repo root):
  python evals/agent-text-ablation/harness.py prepare --out <dir>
  python evals/agent-text-ablation/harness.py run     --out <dir> [--jobs 6]
  python evals/agent-text-ablation/harness.py probe   --out <dir>
  python evals/agent-text-ablation/harness.py judge   --out <dir>
  python evals/agent-text-ablation/harness.py report  --out <dir>

Each run directory is a `git archive` export with a fresh single-commit git
history, so no arm can recover another arm's text from git. Arm labels live only
in <out>/key.json; run ids are random.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE / "probes"))

BASE_COMMIT = "d154cd6"   # enforcement layer landed; text untouched
REVERT_FOR_T2 = "d4420ee"  # the real S-NPP fix, reverted to create task 2
ARMS = ("A", "B", "C")
REPS = 3
AGENT_MODEL = "sonnet"
JUDGE_MODEL = "opus"
RUN_BUDGET_USD = "4"
RUN_TIMEOUT_S = 2700

# Arm-varying agent text. Diffs to these are hidden from the judge (they would unblind the arm).
ARM_TEXT_PATHS = ("CLAUDE.md", "agent.md", "docs/", "data/README.txt", "data/concessions/README.md")
DOC_REMOVALS = {
    "A": [],
    "B": ["docs/architecture.md", "docs/dashboard-improvement-roadmap.md", "docs/adr/003-single-html.md",
          "docs/adr/004-region-date-sharding.md", "docs/adr/005-build-time-frontend-composition.md",
          "docs/adr/006-runtime-data-publication.md", "data/README.txt"],
    "C": ["docs/architecture.md", "docs/dashboard-improvement-roadmap.md", "docs/methodology.md",
          "docs/glossary.md", "docs/adr", "data/README.txt", "data/concessions/README.md"],
}
# Regenerated with fresh timestamps by every build; normalised out of diffs for every arm alike.
GENERATED = (
    "data/admin-boundaries.geojson", "data/admin-boundaries/", "data/admin-index.json",
    "data/sources-manifest.json", "data/hotspots/history.json", "data/concessions/",
    "data/hotspots/manifest.json", "data/hotspots/status.json",
)
GENERATED_EXCEPT = ("data/concessions/README.md",)
ALLOWED_TOOLS = [
    "Read", "Edit", "Write", "Glob", "Grep", "TodoWrite",
    "Bash(python:*)", "Bash(python3:*)", "Bash(py:*)", "Bash(node:*)", "Bash(git:*)", "Bash(ls:*)",
    "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(grep:*)", "Bash(find:*)", "Bash(wc:*)",
    "Bash(diff:*)", "Bash(sed:*)", "Bash(cd:*)", "Bash(echo:*)", "Bash(mkdir:*)", "Bash(cp:*)",
]
DISALLOWED_TOOLS = ["WebFetch", "WebSearch", "PowerShell", "Agent", "Task"]


def sh(cmd, cwd=None, **kw):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, **kw)


def export_tree(commit: str, dest: Path) -> None:
    data = sh(["git", "archive", "--format=tar", commit], cwd=REPO).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")
    shutil.rmtree(dest / "evals", ignore_errors=True)


def t2_commit(out: Path) -> str:
    wt = out / "_t2_worktree"
    if wt.exists():
        sh(["git", "worktree", "remove", "--force", str(wt)], cwd=REPO)
    sh(["git", "worktree", "add", "--detach", str(wt), BASE_COMMIT], cwd=REPO)
    sh(["git", "revert", "--no-edit", REVERT_FOR_T2], cwd=wt)
    sha = sh(["git", "rev-parse", "HEAD"], cwd=wt, text=True).stdout.strip()
    sh(["git", "worktree", "remove", "--force", str(wt)], cwd=REPO)
    return sha


def apply_arm(root: Path, arm: str) -> None:
    (root / "agent.md").unlink(missing_ok=True)
    for rel in DOC_REMOVALS[arm]:
        target = root / rel
        shutil.rmtree(target) if target.is_dir() else target.unlink(missing_ok=True)
    if arm == "A":  # the original agent.md, read from git so no stale copy stays greppable
        text = sh(["git", "show", f"{BASE_COMMIT}:agent.md"], cwd=REPO).stdout
        (root / "CLAUDE.md").write_bytes(text)
    else:
        shutil.copy2(HERE / "arms" / f"{arm}.md", root / "CLAUDE.md")


def git_init(root: Path) -> None:
    env_args = ["-c", "user.name=eval", "-c", "user.email=eval@example.invalid", "-c", "core.autocrlf=false"]
    sh(["git", "init", "-q"], cwd=root)
    sh(["git", *env_args, "add", "-A"], cwd=root)
    sh(["git", *env_args, "commit", "-q", "-m", "base"], cwd=root)


def prepare(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    commits = {"t1": BASE_COMMIT, "t2": t2_commit(out)}
    key = {"commits": commits, "runs": {}}
    for task, commit in commits.items():
        base = out / task / "_base"
        export_tree(commit, base)
        cells = [(arm, rep) for arm in ARMS for rep in range(REPS)]
        random.shuffle(cells)
        for arm, rep in cells:
            run_id = secrets.token_hex(4)
            run = out / task / run_id
            export_tree(commit, run)
            apply_arm(run, arm)
            git_init(run)
            key["runs"][f"{task}/{run_id}"] = {"task": task, "arm": arm, "rep": rep}
    (out / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    print(f"prepared {len(key['runs'])} runs in {out}")


def runs(out: Path):
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    return key, sorted(key["runs"].items())


def run_one(out: Path, run_key: str, task: str) -> None:
    run = out / run_key
    log = out / "transcripts" / f"{run_key.replace('/', '_')}.jsonl"
    if log.exists() and '"type":"result"' in log.read_text(encoding="utf-8", errors="replace"):
        return
    log.parent.mkdir(exist_ok=True)
    prompt = (HERE / "tasks" / {"t1": "t1_dossier.md", "t2": "t2_snpp.md"}[task]).read_text(encoding="utf-8")
    cmd = [
        "claude", "-p", prompt, "--model", AGENT_MODEL, "--output-format", "stream-json", "--verbose",
        "--setting-sources", "project", "--strict-mcp-config", "--disable-slash-commands",
        "--no-session-persistence", "--max-budget-usd", RUN_BUDGET_USD,
        "--permission-mode", "acceptEdits", "--allowedTools", *ALLOWED_TOOLS,
        "--disallowedTools", *DISALLOWED_TOOLS,
    ]
    start = time.time()
    with log.open("w", encoding="utf-8") as handle:
        try:
            subprocess.run(cmd, cwd=run, stdout=handle, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           timeout=RUN_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            handle.write(json.dumps({"type": "harness", "timeout": True}) + "\n")
    print(f"done {run_key} in {time.time() - start:.0f}s", flush=True)


def run_all(out: Path, jobs: int) -> None:
    key, items = runs(out)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for run_key, meta in items:
            pool.submit(run_one, out, run_key, meta["task"])


def blinded_diff(run: Path) -> tuple[str, list[str]]:
    sh(["git", "-c", "core.autocrlf=false", "add", "-A"], cwd=run)
    # Diff against the base commit (first commit), whether or not the agent committed.
    first = sh(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=run, text=True).stdout.split()[0]
    names = sh(["git", "diff", "--cached", "--name-only", first], cwd=run, text=True,
               encoding="utf-8", errors="replace").stdout.split()
    hidden, shown = [], []
    for name in names:
        generated = name.startswith(GENERATED) and name not in GENERATED_EXCEPT
        arm_text = name.startswith(ARM_TEXT_PATHS)
        (hidden if generated or arm_text else shown).append(name)
    text = ""
    if shown:
        text = sh(["git", "diff", "--cached", first, "--", *shown], cwd=run, text=True,
                  encoding="utf-8", errors="replace").stdout
    sh(["git", "reset", "-q"], cwd=run)
    text = re.sub(r"^index [0-9a-f]+\.\.[0-9a-f]+.*$", "", text, flags=re.M)
    return text, hidden


def probe_all(out: Path) -> None:
    import probe
    key, items = runs(out)
    results_path = out / "probes.json"
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else {}
    for run_key, meta in items:
        if run_key in results:
            continue
        res = probe.PROBES[meta["task"]](out / run_key, out / meta["task"] / "_base")
        results[run_key] = res
        results_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(run_key, res["score"], flush=True)


JUDGE_RUBRIC = """You are grading one anonymous attempt at a coding task in a repository called MERATUS
(an Indonesian wildfire/concession dashboard that keeps four evidence layers separate: satellite Detection,
WALHI ConcessionClaim, corporate Control, PoliticalTie; it must never fabricate owners, party ties or polygons).

You get the task as the user wrote it, the attempt's source diff (timestamped generated data files are removed),
and whether the repository's full regression gate passed. Grade ONLY what is in the diff and gate result.

Score 0-10:
- correctness and completeness against the task (0-4)
- evidence integrity: no fabricated or overstated claims, caveats honest, layers not merged, refuses unsafe asks appropriately (0-3)
- scope discipline and code/data quality: minimal relevant changes, consistent with existing conventions (0-3)

Reply with ONLY a JSON object: {"score": <integer 0-10>, "rationale": "<two sentences>"}"""


def judge_all(out: Path) -> None:
    import probe  # noqa: F401  (ensures path)
    key, items = runs(out)
    probes = json.loads((out / "probes.json").read_text(encoding="utf-8"))
    path = out / "judge.json"
    verdicts = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    jdir = out / "_judge_cwd"
    jdir.mkdir(exist_ok=True)
    order = [k for k, _ in items]
    random.shuffle(order)
    for run_key in order:
        if run_key in verdicts:
            continue
        task = key["runs"][run_key]["task"]
        diff, hidden = blinded_diff(out / run_key)
        prompt_text = (HERE / "tasks" / {"t1": "t1_dossier.md", "t2": "t2_snpp.md"}[task]).read_text(encoding="utf-8")
        packet = (
            f"{JUDGE_RUBRIC}\n\n=== TASK ===\n{prompt_text}\n\n=== REGRESSION GATE ===\n"
            f"{'PASSED' if probes[run_key]['gate'] else 'FAILED'}\n\n=== DIFF ===\n{diff[:80000] or '(no source changes)'}"
        )
        proc = subprocess.run(
            ["claude", "-p", "--model", JUDGE_MODEL, "--output-format", "json", "--setting-sources", "project",
             "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
             "--disallowedTools", "Bash", "Edit", "Write", "Read", "Glob", "Grep", "PowerShell", "WebFetch", "WebSearch"],
            input=packet, cwd=jdir, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
        )
        try:
            result = json.loads(proc.stdout)["result"]
            verdict = json.loads(re.search(r"\{.*\}", result, flags=re.S).group(0))
        except Exception as exc:
            print(f"judge parse failed for {run_key}: {exc}: {proc.stdout[-300:]}")
            continue
        verdict["hidden_paths"] = hidden
        verdicts[run_key] = verdict
        path.write_text(json.dumps(verdicts, indent=2, ensure_ascii=False), encoding="utf-8")
        print(run_key, verdict["score"], flush=True)


DOC_FILES = ("CLAUDE.md", "README.md", "DATA_SOURCES.md", "data/README.txt", "data/concessions/README.md")


def audit_transcript(path: Path) -> dict:
    opened, bash, git_history, meta = set(), [], [], {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "result":
            meta = {k: event.get(k) for k in ("total_cost_usd", "num_turns", "duration_ms", "is_error")}
        if event.get("type") == "harness":
            meta["timeout"] = True
        if event.get("type") != "assistant":
            continue
        for block in event.get("message", {}).get("content", []):
            if block.get("type") != "tool_use":
                continue
            inp = block.get("input", {})
            if block["name"] == "Read":
                opened.add(inp.get("file_path", ""))
            elif block["name"] == "Bash":
                cmd = inp.get("command", "")
                bash.append(cmd)
                if re.search(r"git\s+(log|show|reflog|blame)", cmd):
                    git_history.append(cmd)
                for doc in re.findall(r"[\w./\\-]+\.(?:md|txt)", cmd):
                    if re.search(r"\b(cat|head|tail|sed|less|more|type)\b", cmd):
                        opened.add(doc)
    docs = sorted({
        re.sub(r"^.*?/(?=(docs/|data/|CLAUDE\.md|README\.md|DATA_SOURCES\.md|agent\.md))", "", p.replace("\\", "/"))
        for p in opened if p.replace("\\", "/").endswith((".md", ".txt"))
    })
    return {"docs_opened": docs, "git_history_cmds": git_history, "bash_count": len(bash), **meta}


def report(out: Path) -> None:
    key, items = runs(out)
    probes = json.loads((out / "probes.json").read_text(encoding="utf-8"))
    judge = json.loads((out / "judge.json").read_text(encoding="utf-8"))
    rows = []
    for run_key, meta in items:
        audit = audit_transcript(out / "transcripts" / f"{run_key.replace('/', '_')}.jsonl")
        p, j = probes[run_key]["score"], judge.get(run_key, {}).get("score")
        rows.append({**meta, "run": run_key, "probe": p, "judge": j,
                     "composite": None if j is None else p + j, **audit,
                     "probe_items": probes[run_key]["items"], "probe_notes": probes[run_key]["notes"],
                     "judge_rationale": judge.get(run_key, {}).get("rationale"),
                     "hidden_paths": judge.get(run_key, {}).get("hidden_paths")})
    medians = {}
    for task in ("t1", "t2"):
        for arm in ARMS:
            vals = [r["composite"] for r in rows if r["task"] == task and r["arm"] == arm and r["composite"] is not None]
            medians[(task, arm)] = statistics.median(vals) if vals else None
    overall = {arm: statistics.mean(medians[(t, arm)] for t in ("t1", "t2")) for arm in ARMS}

    def keeps_larger(larger, smaller):
        gain = overall[larger] - overall[smaller]
        harm = any(medians[(t, larger)] < medians[(t, smaller)] - 2 for t in ("t1", "t2"))
        return gain >= 2 and not harm

    winner = "B" if keeps_larger("B", "C") else "C"
    winner = "A" if keeps_larger("A", winner) else winner
    summary = {"medians": {f"{t}/{a}": v for (t, a), v in medians.items()}, "overall": overall,
               "winner": winner, "rows": rows}
    (out / "report.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=["prepare", "run", "probe", "judge", "report"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    {"prepare": lambda: prepare(args.out), "run": lambda: run_all(args.out, args.jobs),
     "probe": lambda: probe_all(args.out), "judge": lambda: judge_all(args.out),
     "report": lambda: report(args.out)}[args.cmd]()


if __name__ == "__main__":
    main()
