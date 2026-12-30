#!/usr/bin/env python3
"""Executable evidence-layer contracts for curated MERATUS data.

These checks replace prose rules that used to live in agent.md and
data/README.txt. Each ``check_*`` function returns a list of human-readable
violations (empty list = pass) so tests can assert on both real data and
deliberately broken fixtures.

Run directly to lint the checked-in data:  python scripts/evidence_contracts.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]

UBO_STATUSES = frozenset({"KNOWN", "UNKNOWN", "CAVEAT"})
UNMAPPED_POLITICAL_STATUS = "TIDAK TERPETAKAN"
TIE_CONFIDENCE = frozenset({"tinggi", "sedang", "rendah"})
BOUNDARY_QUALITY = frozenset({"OFFICIAL", "GFW", "PERKIRAAN"})
REQUIRED_DOSSIER_KEYS = (
    "id", "name", "sector", "province", "walhiHotspots", "centroid",
    "uboStatus", "control", "politicalTies", "caveats", "sources",
)
# Generous Indonesia envelope (lon, lat) for sanity-checking WGS84 order.
LON_RANGE = (94.0, 142.0)
LAT_RANGE = (-12.0, 7.0)
# Dossier ids whose caveats must keep a specific mandatory phrase.
MANDATORY_CAVEATS = {"kiani": "Gecko"}
FORBIDDEN_TRACKED = ("package.json", "firms_sea_7d.csv", "firms_kalimantan.json")
FORBIDDEN_HTML = ("maps.google.", "google.com/maps", "maps.googleapis.com")


def is_specific_url(url: Any) -> bool:
    """A citable URL: http(s), has a host, and is not a bare homepage."""
    if not isinstance(url, str):
        return False
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    return parsed.path.strip("/") != "" or bool(parsed.query)


def _sources_ok(sources: Any, where: str, errors: list[str]) -> None:
    if not isinstance(sources, list) or not sources:
        errors.append(f"{where}: needs at least one source with a URL")
        return
    for i, src in enumerate(sources):
        url = src.get("url") if isinstance(src, dict) else None
        if not is_specific_url(url):
            errors.append(f"{where}.sources[{i}]: URL missing or homepage-only: {url!r}")


def check_dossiers(doc: dict) -> list[str]:
    errors: list[str] = []
    for block in ("walhiSummary", "sipongiFallback"):
        if block in doc:
            _sources_ok(doc[block].get("sources"), block, errors)

    seen: set[str] = set()
    for d in doc.get("dossiers", []):
        did = d.get("id", "<no id>")
        where = f"dossier[{did}]"
        for key in REQUIRED_DOSSIER_KEYS:
            if key not in d:
                errors.append(f"{where}: missing key {key!r}")
        if did in seen:
            errors.append(f"{where}: duplicate id")
        seen.add(did)

        centroid = d.get("centroid") or []
        if len(centroid) != 2 or not (
            LAT_RANGE[0] <= centroid[0] <= LAT_RANGE[1]
            and LON_RANGE[0] <= centroid[1] <= LON_RANGE[1]
        ):
            errors.append(f"{where}: centroid must be [lat, lon] inside Indonesia: {centroid}")

        if not d.get("caveats"):
            errors.append(f"{where}: caveats must not be empty")
        for dossier_id, phrase in MANDATORY_CAVEATS.items():
            if did == dossier_id and not any(phrase in c for c in d.get("caveats", [])):
                errors.append(f"{where}: mandatory caveat mentioning {phrase!r} was removed")

        sources = d.get("sources") or []
        _sources_ok(sources, where, errors)
        source_ids = {s.get("id") for s in sources if isinstance(s, dict)}

        status = d.get("uboStatus")
        control = d.get("control") or {}
        if status not in UBO_STATUSES:
            errors.append(f"{where}: uboStatus {status!r} not in {sorted(UBO_STATUSES)}")
        if status == "UNKNOWN" and control.get("group"):
            errors.append(f"{where}: uboStatus UNKNOWN but control.group is set")
        if status in {"KNOWN", "CAVEAT"} and not control.get("group"):
            errors.append(f"{where}: uboStatus {status} requires control.group")

        person_ids = {p.get("id") for p in control.get("persons", []) or []}
        ties = d.get("politicalTies") or []
        if not ties and d.get("politicalStatus") != UNMAPPED_POLITICAL_STATUS:
            errors.append(f"{where}: no politicalTies -> politicalStatus must be {UNMAPPED_POLITICAL_STATUS!r}")
        if ties and d.get("politicalStatus") == UNMAPPED_POLITICAL_STATUS:
            errors.append(f"{where}: politicalTies present but politicalStatus says unmapped")
        for i, tie in enumerate(ties):
            tw = f"{where}.politicalTies[{i}]"
            if tie.get("confidence") not in TIE_CONFIDENCE:
                errors.append(f"{tw}: confidence {tie.get('confidence')!r} not in {sorted(TIE_CONFIDENCE)}")
            if tie.get("personId") not in person_ids:
                errors.append(f"{tw}: personId {tie.get('personId')!r} not in control.persons")
            refs = tie.get("sources") or []
            if not refs:
                errors.append(f"{tw}: political tie needs a source id")
            for ref in refs:
                if ref not in source_ids:
                    errors.append(f"{tw}: source {ref!r} not defined in dossier sources")
    return errors


def _rings(geometry: dict) -> list[list[list[float]]]:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return list(coords)
    if gtype == "MultiPolygon":
        return [ring for poly in coords for ring in poly]
    return []


def is_centroid_box(ring: list[list[float]], centroid: list[float] | None) -> bool:
    """True for an axis-aligned rectangle centred on the dossier centroid.

    Real BIG WIUP permits are often lon/lat rectangles, so a rectangle alone is
    fine; a rectangle drawn symmetrically around the navigation centroid is the
    fabricated "make it look complete" box that must never ship.
    """
    if not centroid or len(centroid) != 2:
        return False
    pts = [tuple(p[:2]) for p in ring]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    xs = sorted({p[0] for p in pts})
    ys = sorted({p[1] for p in pts})
    if len(pts) != 4 or len(xs) != 2 or len(ys) != 2:
        return False
    lat, lon = centroid
    return abs((xs[0] + xs[1]) / 2 - lon) < 0.01 and abs((ys[0] + ys[1]) / 2 - lat) < 0.01


def check_boundaries(doc: dict, centroids: dict[str, list[float]]) -> list[str]:
    errors: list[str] = []
    for i, feature in enumerate(doc.get("features", [])):
        props = feature.get("properties") or {}
        geom = feature.get("geometry") or {}
        where = f"boundaries.features[{i}]({props.get('dossierId')})"
        if props.get("dossierId") not in centroids:
            errors.append(f"{where}: dossierId must match a dossier id")
        if props.get("quality") not in BOUNDARY_QUALITY:
            errors.append(f"{where}: quality {props.get('quality')!r} not in {sorted(BOUNDARY_QUALITY)}")
        if not props.get("source"):
            errors.append(f"{where}: source text required")
        if not is_specific_url(props.get("sourceUrl")):
            errors.append(f"{where}: sourceUrl must be a specific verifiable URL")
        if geom.get("type") not in {"Polygon", "MultiPolygon"}:
            errors.append(f"{where}: geometry must be Polygon or MultiPolygon")
        for ring in _rings(geom):
            if is_centroid_box(ring, centroids.get(props.get("dossierId"))):
                errors.append(f"{where}: rectangle centred on the dossier centroid is a dummy box, not a sourced boundary")
            for lon, lat, *_ in ring:
                if not (LON_RANGE[0] <= lon <= LON_RANGE[1] and LAT_RANGE[0] <= lat <= LAT_RANGE[1]):
                    errors.append(f"{where}: coordinate ({lon}, {lat}) outside Indonesia or not lon/lat order")
                    break
    return errors


def check_land_holdings(doc: dict) -> list[str]:
    errors: list[str] = []
    meta = doc.get("meta", {})
    holdings = doc.get("holdings", [])
    if meta.get("recordCount") != len(holdings):
        errors.append(f"land-holdings: meta.recordCount {meta.get('recordCount')} != {len(holdings)} holdings")
    for h in holdings:
        where = f"land-holdings[{h.get('id')}]"
        if "walhiHotspots" in h:
            errors.append(f"{where}: walhiHotspots belongs to ConcessionClaim, not the Control inventory")
        if meta.get("geometryIncluded") is False and "geometry" in h:
            errors.append(f"{where}: geometryIncluded is false but record carries geometry")
        _sources_ok(h.get("sources"), where, errors)
    return errors


def check_legacy_dossier_mirror(primary: dict, legacy: dict) -> list[str]:
    if primary != legacy:
        return ["data/dossiers.json must stay identical to data/dossiers/kalimantan.json"]
    return []


def check_repo_hygiene(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    try:
        tracked = subprocess.run(
            ["git", "ls-files"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        tracked = []
    for path in tracked:
        name = path.rsplit("/", 1)[-1]
        if name in FORBIDDEN_TRACKED:
            errors.append(f"tracked file not allowed (no npm toolchain / no probe intermediates): {path}")
    html = (root / "index.html").read_text(encoding="utf-8")
    for needle in FORBIDDEN_HTML:
        if needle in html:
            errors.append(f"index.html: Google Maps is not a FIRMS substitute ({needle})")
    return errors


def load(rel: str) -> Any:
    with (ROOT / rel).open(encoding="utf-8") as handle:
        return json.load(handle)


def check_all() -> list[str]:
    dossiers = load("data/dossiers/kalimantan.json")
    centroids = {d["id"]: d.get("centroid") for d in dossiers["dossiers"]}
    return (
        check_dossiers(dossiers)
        + check_legacy_dossier_mirror(dossiers, load("data/dossiers.json"))
        + check_boundaries(load("data/boundaries.geojson"), centroids)
        + check_land_holdings(load("data/affiliated-land-holdings.json"))
        + check_repo_hygiene()
    )


def main() -> int:
    errors = check_all()
    for err in errors:
        print(f"evidence-contract: {err}", file=sys.stderr)
    if not errors:
        print("evidence contracts: all checks passed")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
