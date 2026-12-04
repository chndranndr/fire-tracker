"""Prose must not contradict code: a retired FIRMS platform may only be mentioned as retired/historical.

d4420ee retired S-NPP in code but left it listed as a live stream in four docs. This test reads the live
platform list from ingest_firms.SOURCES, so the next retirement cannot drift silently either.
"""

import importlib.util
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ingest_firms", ROOT / "scripts" / "ingest_firms.py")
ingest_firms = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(ingest_firms)

ALL_PLATFORMS = {"S-NPP": r"S-?NPP", "NOAA-20": r"NOAA-?20", "NOAA-21": r"NOAA-?21"}
RETIREMENT_WORDS = re.compile(
    r"retired|ceased|historical|historis|dihentikan|pensiun|legacy|riwayat|arsip|archive|berhenti", re.IGNORECASE
)


def tracked_docs():
    try:
        files = subprocess.run(["git", "ls-files", "*.md", "*.txt"], cwd=ROOT, check=True,
                               capture_output=True, text=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        files = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*.md")]
    return [f for f in files if not f.startswith("evals/")]


class DocDriftTests(unittest.TestCase):
    def test_retired_platforms_only_mentioned_as_retired(self):
        live = {platform for _, platform in ingest_firms.SOURCES}
        retired = {name: pattern for name, pattern in ALL_PLATFORMS.items() if name not in live}
        offenders = []
        for rel in tracked_docs():
            path = ROOT / rel
            if not path.exists():
                continue
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for name, pattern in retired.items():
                    if re.search(pattern, line) and not RETIREMENT_WORDS.search(line):
                        offenders.append(f"{rel}:{lineno}: {name} presented as live: {line.strip()[:100]}")
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_relative_markdown_links_resolve(self):
        broken = []
        for rel in tracked_docs():
            path = ROOT / rel
            if not path.exists() or path.suffix != ".md":
                continue
            for target in re.findall(r"\]\(([^)\s#]+)(?:#[^)]*)?\)", path.read_text(encoding="utf-8")):
                if re.match(r"[a-z]+:", target):
                    continue
                if not (path.parent / target).exists():
                    broken.append(f"{rel}: {target}")
        self.assertEqual(broken, [], "\n".join(broken))

    def test_ui_labels_do_not_list_retired_platforms_as_live(self):
        # Ablation runs repeatedly left "VIIRS (S-NPP, NOAA-20, NOAA-21)" product labels in v2_contracts.py.
        live = {platform for _, platform in ingest_firms.SOURCES}
        retired = [pattern for name, pattern in ALL_PLATFORMS.items() if name not in live]
        any_platform = "|".join(ALL_PLATFORMS.values())
        offenders = []
        for path in sorted((ROOT / "scripts").glob("*.py")):
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                # Quoted labels, plus list literals like `or ["S-NPP", "NOAA-20"]` (indexOf accept-lists are fine).
                candidates = re.findall(r'"([^"\n]*)"', line)
                if ".indexOf(" not in line:
                    candidates += re.findall(r"\[([^\]\n]*)\]", line)
                for literal in candidates:
                    names = re.findall(any_platform, literal)
                    if len(names) > 1 and any(re.search(p, literal) for p in retired) \
                            and not RETIREMENT_WORDS.search(literal):
                        offenders.append(f"scripts/{path.name}:{lineno}: {literal[:100]}")
        self.assertEqual(offenders, [], "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
