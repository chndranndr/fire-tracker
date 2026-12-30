"""Compare two ingest implementations on the same offline input.

From the repo root (no API key needed):
    git show 674eea3:scripts/ingest_firms.py > /tmp/base_ingest.py
    python benchmarks/firms_ingest.py /tmp/base_ingest.py

Sample committed observations + a deterministic sea/land grid. Include
normalization, validation, tagging, and JSON writes. Exclude network/durable
history restoration and the separate dashboard build.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import statistics
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def rows_by_platform():
    rows = {"NOAA-20": [], "NOAA-21": []}
    for shard in sorted((ROOT / "data/hotspots").glob("*/*.json")):
        for p in json.loads(shard.read_text(encoding="utf-8"))["points"][::24]:
            if p["platform"] in rows:
                rows[p["platform"]].append(dict(
                    latitude=str(p["lat"]), longitude=str(p["lon"]), acq_date=p["date"],
                    acq_time=p["time"], satellite=p["platform"], confidence=p["conf"],
                    frp=str(p.get("frp", 0)),
                ))
    for lon in range(95, 142):
        for lat in range(-10, 7):
            rows["NOAA-20"].append(dict(latitude=str(lat), longitude=str(lon),
                acq_date="2026-08-27", acq_time="2200", satellite="NOAA-20"))
    return rows


def load_ingest(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def trial(mod, rows):
    def offline_fetch(url):
        return next(rows[platform] for source, platform in mod.SOURCES if source in url)

    with tempfile.TemporaryDirectory() as temp:
        d = Path(temp)
        args = SimpleNamespace(
            output=d/"firms.json", status=d/"status.json", shard_root=d/"shards",
            national_status=d/"shards/status.json", archive_dir=None, durable_store_dir=None,
            boundary=ROOT/"data/kalimantan-indonesia.geojson", regions=ROOT/"data/regions.json",
            map_key="offline-test",
        )
        fixed = datetime(2026, 8, 28, tzinfo=timezone.utc)
        with patch.object(mod, "fetch_csv", offline_fetch), patch.object(mod, "utc_now", return_value=fixed), \
                patch.dict(os.environ, {"FIRMS_HISTORY_STORE_DIR": ""}), contextlib.redirect_stdout(io.StringIO()):
            cpu = time.process_time()
            wall = time.perf_counter()
            if mod.run(args) != 0:
                raise RuntimeError("offline ingestion rejected fixture")
            cpu, wall = time.process_time() - cpu, time.perf_counter() - wall
        digest = hashlib.sha256()
        for f in sorted(d.rglob("*.json")):
            digest.update(f.relative_to(d).as_posix().encode() + b"\0" + f.read_bytes())
        return cpu, wall, digest.hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    mods = [load_ingest(args.baseline, "base"), load_ingest(ROOT/"scripts/ingest_firms.py", "current")]
    results = [[], []]
    rows = rows_by_platform()
    for i in range(7):
        for k in ((0, 1) if i % 2 == 0 else (1, 0)):
            results[k].append(trial(mods[k], rows))
    digests = {entry[2] for runs in results for entry in runs}
    if len(digests) != 1:
        raise ValueError("generated files differ across runs")
    print("input rows:", sum(map(len, rows.values())), "output SHA-256:", digests.pop())
    for label, runs in zip(("baseline", "current"), results):
        print(label, "median seconds:", "CPU", statistics.median(x[0] for x in runs),
              "wall", statistics.median(x[1] for x in runs))
