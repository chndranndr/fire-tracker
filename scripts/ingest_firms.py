#!/usr/bin/env python3
"""Fetch, validate, normalize, shard, and publish the MERATUS FIRMS dataset.

The pipeline fetches the Indonesia FIRMS window once per satellite, filters
detections against a checked-in Indonesia country polygon, classifies each
island polygon into a logical region, and writes region/date shards for the
static frontend.

During the frontend migration it also keeps writing the legacy data/firms.json
payload so the current production page remains backwards compatible.

The script is dependency-free so it can run in GitHub Actions. It fails closed:
a failed or suspicious fetch updates only firms-status.json and leaves the last
known-good datasets untouched.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_ROOT = "https://firms.modaps.eosdis.nasa.gov/api/area/"
AREA = "94.5,-11.5,141.5,6.5"
COVERAGE_ID = "indonesia"
SOURCES = (
    # Suomi NPP (VIIRS_SNPP_NRT) operational NRT data ceased permanently on 2026-11-02 13:00 UTC.
    ("VIIRS_NOAA20_NRT", "NOAA-20"),
    ("VIIRS_NOAA21_NRT", "NOAA-21"),
)

INDONESIA_BBOX = (94.5, -11.5, 141.5, 6.5)
ROOT = Path(__file__).resolve().parent.parent
# This file already contains the Natural Earth Indonesia MultiPolygon. Its old
# name is kept temporarily to avoid duplicating a large checked-in artifact.
DEFAULT_BOUNDARY = ROOT / "data" / "kalimantan-indonesia.geojson"
DEFAULT_REGIONS = ROOT / "data" / "regions.json"
DEFAULT_SHARD_ROOT = ROOT / "data" / "hotspots"
DEFAULT_NATIONAL_STATUS = DEFAULT_SHARD_ROOT / "status.json"

EXPECTED_PLATFORMS = frozenset(platform for _, platform in SOURCES)
MIN_TOTAL_RETENTION = 0.25
MIN_SOURCE_RETENTION = 0.50
MAX_SOURCE_OBSERVATION_AGE_HOURS = 72
PIPELINE_VERSION = "4"

REGION_ORDER = (
    "sumatra",
    "jawa",
    "kalimantan",
    "sulawesi",
    "bali-nusra",
    "maluku",
    "papua",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_iso_utc(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        json.dump(payload, tmp, ensure_ascii=False, separators=(",", ":"))
        tmp.write("\n")
        temp_name = tmp.name
    Path(temp_name).replace(path)


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def parse_csv_body(body: bytes) -> list[dict[str, str]]:
    text = body.decode("utf-8-sig")
    if not text.strip() or text.lstrip().startswith("<"):
        raise ValueError("FIRMS returned an empty or non-CSV response")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "latitude" not in reader.fieldnames or "longitude" not in reader.fieldnames:
        raise ValueError("FIRMS response is missing latitude/longitude columns")
    return list(reader)


def fetch_csv(url: str) -> list[dict[str, str]]:
    request = Request(url, headers={"User-Agent": "MERATUS FIRMS pipeline/4"})
    try:
        with urlopen(request, timeout=30) as response:
            body = response.read()
    except (URLError, TimeoutError) as urllib_error:
        try:
            result = subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--location",
                    "--ipv4",
                    "--connect-timeout",
                    "20",
                    "--max-time",
                    "90",
                    "--user-agent",
                    "MERATUS FIRMS pipeline/4",
                    url,
                ],
                check=True,
                capture_output=True,
                timeout=100,
            )
            body = result.stdout
        except (FileNotFoundError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as curl_error:
            raise urllib_error from curl_error
    return parse_csv_body(body)


def as_float(row: dict[str, str], key: str) -> float | None:
    value = row.get(key)
    if value in (None, "", "null", "None"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_confidence(value: str | None) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"h", "high"}:
        return "high"
    if raw in {"l", "low"}:
        return "low"
    return "nominal"


def normalize_platform(value: str | None, fallback: str) -> str:
    raw = str(value or "").strip().upper().replace("_", "-")
    if raw in {"N", "SNPP", "S-NPP"}:
        return "S-NPP"
    if raw in {"N20", "NOAA20", "NOAA-20"}:
        return "NOAA-20"
    if raw in {"N21", "NOAA21", "NOAA-21"}:
        return "NOAA-21"
    return fallback


def in_box(lon: float, lat: float, box: tuple[float, float, float, float]) -> bool:
    west, south, east, north = box
    return west <= lon <= east and south <= lat <= north


SEGMENT_EPS = 1e-9


def point_on_segment(lon: float, lat: float, start: list[float], end: list[float]) -> bool:
    x1, y1 = start
    x2, y2 = end
    cross = (lon - x1) * (y2 - y1) - (lat - y1) * (x2 - x1)
    if abs(cross) > SEGMENT_EPS:
        return False
    return min(x1, x2) - SEGMENT_EPS <= lon <= max(x1, x2) + SEGMENT_EPS and min(y1, y2) - SEGMENT_EPS <= lat <= max(y1, y2) + SEGMENT_EPS


def point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    for index, current in enumerate(ring):
        previous = ring[index - 1]
        if point_on_segment(lon, lat, previous, current):
            return True
        x1, y1 = previous
        x2, y2 = current
        if (y1 > lat) != (y2 > lat):
            crossing_lon = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            if lon < crossing_lon:
                inside = not inside
    return inside


def point_in_polygon(lon: float, lat: float, polygon: list[list[list[float]]]) -> bool:
    if not polygon or not point_in_ring(lon, lat, polygon[0]):
        return False
    return not any(point_in_ring(lon, lat, hole) for hole in polygon[1:])


class PolygonIndex(NamedTuple):
    """An immutable per-ingest snapshot, never serialized to output GeoJSON."""
    components: tuple


def _boundary_array(value, label: str) -> list | tuple:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"boundary {label} must be an array")
    return value


def _boundary_xy(point) -> tuple[float, float]:
    if isinstance(point, (list, tuple)) and len(point) == 2:
        try:
            if all(type(n) in (int, float) and math.isfinite(n) for n in point):
                return tuple(point)
        except OverflowError:
            pass
    raise ValueError("boundary position must be a pair of finite numeric coordinates")


def prepare_polygon_index(geometry: dict) -> PolygonIndex:
    components = []
    for polygon in iter_polygons(geometry):
        rings = tuple(tuple(_boundary_xy(pt) for pt in _boundary_array(ring, "ring"))
                      for ring in _boundary_array(polygon, "polygon"))
        if not rings or not rings[0]:
            if any(rings):
                raise ValueError("boundary polygon with holes must have an exterior ring")
            continue
        xs, ys = zip(*rings[0])
        # point_on_segment includes edges with a tolerance; a tighter envelope
        # could discard points that the exact test considers to be on the edge.
        bounds = (min(xs) - SEGMENT_EPS, min(ys) - SEGMENT_EPS,
                  max(xs) + SEGMENT_EPS, max(ys) + SEGMENT_EPS)
        components.append((bounds, rings))
    return PolygonIndex(tuple(components))


def point_in_geometry(lon: float, lat: float, geometry: dict | PolygonIndex) -> bool:
    if isinstance(geometry, PolygonIndex):
        return any(in_box(lon, lat, bounds) and point_in_polygon(lon, lat, rings)
                   for bounds, rings in geometry.components)
    if not geometry:
        return False
    if geometry.get("type") == "Polygon":
        return point_in_polygon(lon, lat, geometry.get("coordinates", []))
    if geometry.get("type") == "MultiPolygon":
        return any(point_in_polygon(lon, lat, polygon) for polygon in geometry.get("coordinates", []))
    return False


def iter_polygons(geometry: dict):
    if geometry.get("type") == "Polygon":
        yield geometry.get("coordinates", [])
    elif geometry.get("type") == "MultiPolygon":
        yield from _boundary_array(geometry.get("coordinates", []), "MultiPolygon coordinates")


def load_boundary_geometry(path: Path) -> tuple[dict, dict]:
    payload = load_json(path)
    features = payload.get("features", []) if isinstance(payload, dict) else []
    geometries = [feature.get("geometry") for feature in features if feature.get("geometry")]
    if not geometries:
        raise ValueError(f"boundary filter has no geometry: {path}")
    metadata = payload.get("metadata", {}) if isinstance(payload, dict) else {}
    return {"type": "GeometryCollection", "geometries": geometries}, metadata


def is_indonesia(lon: float, lat: float, boundary_geometry: dict) -> bool:
    if not in_box(lon, lat, INDONESIA_BBOX):
        return False
    return any(point_in_geometry(lon, lat, geometry) for geometry in boundary_geometry.get("geometries", []))


def polygon_centroid_hint(polygon: list[list[list[float]]]) -> tuple[float, float]:
    """Return a cheap representative point used only to label island components."""
    if not polygon or not polygon[0]:
        raise ValueError("cannot classify an empty polygon")
    ring = polygon[0]
    points = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
    if not points:
        raise ValueError("cannot classify a polygon without vertices")
    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def classify_component(lon: float, lat: float) -> str:
    """Classify one Natural Earth Indonesia island polygon into a logical region.

    The country boundary already separates individual island polygons, so these
    centroid rules do not classify raw FIRMS points directly. Raw points are
    later matched against the resulting region polygons.
    """
    if 114.0 <= lon <= 126.5 and lat <= -7.0:
        return "bali-nusra"
    if 104.5 <= lon < 115.5 and lat <= -5.0:
        return "jawa"
    if lon >= 130.0:
        if lat <= -5.2 and lon < 136.0:
            return "maluku"
        return "papua"
    if lon >= 124.0:
        return "maluku"
    if 117.5 <= lon < 125.5 and -7.0 < lat <= 2.5:
        return "sulawesi"
    if 108.5 <= lon < 119.5 and -5.0 < lat <= 5.0:
        return "kalimantan"
    return "sumatra"


def build_region_geometries(boundary_geometry: dict) -> dict[str, dict]:
    grouped: dict[str, list] = {region: [] for region in REGION_ORDER}
    for geometry in boundary_geometry.get("geometries", []):
        for polygon in iter_polygons(geometry):
            lon, lat = polygon_centroid_hint(polygon)
            grouped[classify_component(lon, lat)].append(polygon)

    missing = [region for region, polygons in grouped.items() if not polygons]
    if missing:
        raise ValueError(f"Indonesia boundary produced empty logical region(s): {', '.join(missing)}")

    return {
        region: {"type": "MultiPolygon", "coordinates": polygons}
        for region, polygons in grouped.items()
    }


def region_for_point(lon: float, lat: float, region_geometries: dict[str, dict | PolygonIndex]) -> str | None:
    for region in REGION_ORDER:
        geometry = region_geometries.get(region)
        if geometry and point_in_geometry(lon, lat, geometry):
            return region
    return None


def observation_id(platform: str, date: str, time: str, lat: float, lon: float) -> str:
    return f"{platform}|{date}|{time.zfill(4)}|{lat:.5f}|{lon:.5f}"


def normalize_row(row: dict[str, str], fallback_platform: str, boundary_geometry: dict) -> dict | None:
    lat = as_float(row, "latitude")
    lon = as_float(row, "longitude")
    date = str(row.get("acq_date") or "").strip()
    time = str(row.get("acq_time") or "").strip().zfill(4)
    if lat is None or lon is None or not date or not is_indonesia(lon, lat, boundary_geometry):
        return None

    platform = normalize_platform(row.get("satellite"), fallback_platform)
    point = {
        "observationId": observation_id(platform, date, time, lat, lon),
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "b4": as_float(row, "bright_ti4"),
        "b5": as_float(row, "bright_ti5"),
        "frp": as_float(row, "frp"),
        "date": date,
        "time": time,
        "sat": str(row.get("satellite") or platform),
        "platform": platform,
        "conf": normalize_confidence(row.get("confidence")),
        "confidenceRaw": row.get("confidence"),
        "dn": str(row.get("daynight") or "").strip() or None,
        "scan": as_float(row, "scan"),
        "track": as_float(row, "track"),
        "version": row.get("version"),
    }
    return {key: value for key, value in point.items() if value is not None}


def detection_datetime(point: dict) -> datetime | None:
    try:
        return datetime.strptime(
            f"{point['date']} {str(point.get('time', '0000')).zfill(4)}", "%Y-%m-%d %H%M"
        ).replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError):
        return None


def source_observation_summary(points: list[dict]) -> dict[str, dict]:
    summary: dict[str, dict] = {}
    for point in points:
        platform = point.get("platform")
        acquired = detection_datetime(point)
        if not platform or not acquired:
            continue
        entry = summary.setdefault(platform, {"count": 0, "newest": acquired, "oldest": acquired})
        entry["count"] += 1
        entry["newest"] = max(entry["newest"], acquired)
        entry["oldest"] = min(entry["oldest"], acquired)
    return summary


def validate(
    points: list[dict],
    previous_meta: dict,
    source_summary: dict[str, dict],
    boundary_geometry: dict,
    region_geometries: dict[str, dict | PolygonIndex],
    now: datetime,
) -> None:
    if not points:
        raise ValueError("validation rejected an empty Indonesia dataset")

    same_coverage = previous_meta.get("coverageId") == COVERAGE_ID
    prev_sync = parse_iso_utc(previous_meta.get("lastSuccessfulSync"))
    baseline_fresh = (
        prev_sync is None
        or (now - prev_sync).total_seconds() / 3600 <= MAX_SOURCE_OBSERVATION_AGE_HOURS
    )
    # Validate comparable periods only (#2): compare rolling-window count against previous rolling-window count
    # Never compare a 5-day ingestion window against cumulative multi-week historical totals!
    previous_rolling_count = (
        previous_meta.get("rollingWindowCount")
        if same_coverage and baseline_fresh
        else None
    )
    if previous_rolling_count is None and same_coverage and baseline_fresh and not previous_meta.get("historyPreserved"):
        previous_rolling_count = previous_meta.get("count")

    if (
        previous_rolling_count
        and previous_rolling_count >= 100
        and len(points) < max(100, int(previous_rolling_count * MIN_TOTAL_RETENTION))
    ):
        raise ValueError(
            f"validation rejected suspicious aggregate count drop: {len(points)} vs previous rolling window {previous_rolling_count}"
        )

    missing_sources = sorted(EXPECTED_PLATFORMS - set(source_summary))
    if missing_sources:
        raise ValueError(f"validation rejected missing or empty satellite source(s): {', '.join(missing_sources)}")

    previous_source_counts = (
        (
            previous_meta.get("rollingWindowSourceCounts")
            or (previous_meta.get("sourceCounts") if not previous_meta.get("historyPreserved") else {})
        )
        if same_coverage and baseline_fresh
        else {}
    )
    if isinstance(previous_source_counts, dict):
        for platform in EXPECTED_PLATFORMS:
            prev_src_cnt = previous_source_counts.get(platform)
            current_count = source_summary[platform]["count"]
            if prev_src_cnt and current_count < max(10, int(prev_src_cnt * MIN_SOURCE_RETENTION)):
                raise ValueError(
                    f"validation rejected suspicious {platform} count drop: {current_count} vs previous rolling {prev_src_cnt}"
                )

    for platform, entry in source_summary.items():
        age_hours = (now - entry["newest"]).total_seconds() / 3600
        if age_hours > MAX_SOURCE_OBSERVATION_AGE_HOURS:
            raise ValueError(
                f"validation rejected stale {platform} observations: newest is {age_hours:.1f} hours old"
            )

    for point in points:
        lat, lon = point.get("lat"), point.get("lon")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            raise ValueError("validation found a non-numeric coordinate")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("validation found an out-of-range coordinate")
        if not is_indonesia(lon, lat, boundary_geometry):
            raise ValueError("validation found a point outside the Indonesia filter")
        if point.get("platform") not in EXPECTED_PLATFORMS:
            raise ValueError(f"validation found an unknown platform: {point.get('platform')}")
        if detection_datetime(point) is None:
            raise ValueError("validation found an invalid acquisition timestamp")
        if region_for_point(lon, lat, region_geometries) is None:
            raise ValueError("validation could not assign an Indonesia point to a logical region")


def load_regions(path: Path) -> list[dict]:
    payload = load_json(path)
    regions = payload.get("regions", []) if isinstance(payload, dict) else []
    ids = [region.get("id") for region in regions]
    if ids != list(REGION_ORDER):
        raise ValueError(
            f"region config order must be {', '.join(REGION_ORDER)}; got {', '.join(str(value) for value in ids)}"
        )
    return regions


def attach_regions(points: list[dict], region_geometries: dict[str, dict | PolygonIndex]) -> list[dict]:
    result = []
    for point in points:
        region = region_for_point(point["lon"], point["lat"], region_geometries)
        if region is None:
            raise ValueError(
                f"could not assign point to region: {point.get('observationId', 'unknown')}"
            )
        enriched = dict(point)
        enriched["region"] = region
        result.append(enriched)
    return result


def merge_points_idempotent(existing_points: list[dict], incoming_points: list[dict]) -> list[dict]:
    """Deduplicate FIRMS observations by observationId without merging distinct passes (#16).

    Observation identity is (platform, acq_date, acq_time, lat_5dp, lon_5dp).
    Different satellite passes (S-NPP, NOAA-20, NOAA-21) or different acquisition
    times remain distinct observations and are never collapsed into one hypothetical fire.
    """
    by_id: dict[str, dict] = {}
    for pt in existing_points or []:
        if not isinstance(pt, dict):
            continue
        oid = pt.get("observationId")
        if not oid and pt.get("platform") and pt.get("date") and pt.get("lat") is not None and pt.get("lon") is not None:
            oid = observation_id(
                str(pt["platform"]),
                str(pt["date"]),
                str(pt.get("time", "0000")),
                float(pt["lat"]),
                float(pt["lon"]),
            )
            pt = dict(pt, observationId=oid)
        if oid:
            by_id[str(oid)] = pt

    for pt in incoming_points or []:
        if not isinstance(pt, dict):
            continue
        oid = pt.get("observationId")
        if not oid and pt.get("platform") and pt.get("date") and pt.get("lat") is not None and pt.get("lon") is not None:
            oid = observation_id(
                str(pt["platform"]),
                str(pt["date"]),
                str(pt.get("time", "0000")),
                float(pt["lat"]),
                float(pt["lon"]),
            )
            pt = dict(pt, observationId=oid)
        if oid:
            by_id[str(oid)] = pt

    return sorted(
        by_id.values(),
        key=lambda point: (
            str(point.get("date", "")),
            str(point.get("time", "0000")),
            str(point.get("platform", "")),
            float(point.get("lat", 0.0)),
            float(point.get("lon", 0.0)),
        ),
    )


def summarize_day_points(
    day_points: list[dict],
    is_latest_global_date: bool = False,
    has_subsequent_date: bool = False,
    now_utc: datetime | None = None,
) -> dict:
    """Compute per-day platform, confidence, timestamp, and completeness metadata (#16, #17, #4)."""
    by_platform: dict[str, int] = defaultdict(int)
    by_conf: dict[str, int] = defaultdict(int)
    acquired_dts: list[datetime] = []
    for pt in day_points:
        plat = str(pt.get("platform") or "")
        if plat:
            by_platform[plat] += 1
        conf = str(pt.get("conf") or "nominal")
        by_conf[conf] += 1
        dt = detection_datetime(pt)
        if dt is not None:
            acquired_dts.append(dt)

    oldest_iso = iso_utc(min(acquired_dts)) if acquired_dts else None
    newest_iso = iso_utc(max(acquired_dts)) if acquired_dts else None
    newest_time_hhmm = max((str(pt.get("time", "0000")).zfill(4) for pt in day_points), default="0000")

    ref_now = now_utc or utc_now()
    date_str = str(day_points[0]["date"]) if day_points else ""
    completeness = "complete"
    try:
        day_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        end_of_day_utc = datetime(
            day_date.year, day_date.month, day_date.day, 23, 59, 59, tzinfo=timezone.utc
        )
        if ref_now < end_of_day_utc:
            completeness = "partial"
        elif is_latest_global_date and not has_subsequent_date and newest_time_hhmm < "2300":
            completeness = "partial"
    except (ValueError, TypeError):
        if is_latest_global_date:
            completeness = "partial"

    return {
        "byPlatform": dict(sorted(by_platform.items())),
        "byConfidence": dict(sorted(by_conf.items())),
        "oldestDetectionUtc": oldest_iso,
        "newestDetectionUtc": newest_iso,
        "newestTimeUtc": newest_time_hhmm,
        "completeness": completeness,
        "validationStatus": "validated",
    }


def _resolve_durable_region_dir(durable_store_dir: Path, region_id: str) -> Path:
    nested = durable_store_dir / "hotspots" / region_id
    if nested.exists():
        return nested
    direct = durable_store_dir / region_id
    if direct.exists():
        return direct
    return nested


def restore_durable_hotspot_store(
    shard_root: Path,
    durable_store_dir: Path | None,
    regions: list[dict],
    output_path: Path | None = None,
    status_path: Path | None = None,
    national_status_path: Path | None = None,
) -> dict:
    """Restore multi-day FIRMS history from a durable store directory before ingestion.

    Idempotently merges any durable per-region daily shards with local shards so
    ephemeral CI runners recover full multi-day history prior to fetching new NRT
    window points.
    """
    if durable_store_dir is None or not durable_store_dir.exists():
        return {"restored": False, "restoredDays": 0, "restoredPoints": 0}

    restored_days = 0
    restored_points = 0
    for region_meta in regions:
        rid = region_meta["id"]
        src_dir = _resolve_durable_region_dir(durable_store_dir, rid)
        if not src_dir.exists():
            continue
        dst_dir = shard_root / rid
        for src_file in sorted(src_dir.glob("*.json")):
            src_payload = load_json(src_file)
            if not isinstance(src_payload, dict):
                continue
            src_pts = src_payload.get("points") if isinstance(src_payload.get("points"), list) else []
            dst_file = dst_dir / src_file.name
            dst_payload = load_json(dst_file) if dst_file.exists() else {}
            dst_pts = dst_payload.get("points") if isinstance(dst_payload, dict) and isinstance(dst_payload.get("points"), list) else []
            merged_pts = merge_points_idempotent(dst_pts, src_pts)
            meta = dict(src_payload.get("meta") or {})
            if isinstance(dst_payload, dict) and isinstance(dst_payload.get("meta"), dict):
                dst_sync = str(dst_payload["meta"].get("lastSuccessfulSync") or "")
                src_sync = str(meta.get("lastSuccessfulSync") or "")
                if dst_sync > src_sync:
                    meta = dict(dst_payload["meta"])
            meta["count"] = len(merged_pts)
            write_json_atomic(dst_file, {"meta": meta, "points": merged_pts})
            restored_days += 1
            restored_points += len(merged_pts)

    for rel_candidates, target in [
        (["hotspots/manifest.json", "manifest.json"], shard_root / "manifest.json"),
        (["hotspots/history.json", "history.json"], shard_root / "history.json"),
        (["hotspots/status.json", "status.json"], national_status_path),
        (["firms.json"], output_path),
        (["firms-status.json"], status_path),
    ]:
        if target is None:
            continue
        for rel in rel_candidates:
            candidate = durable_store_dir / rel
            if not candidate.exists():
                continue
            cand_data = load_json(candidate)
            if not isinstance(cand_data, dict):
                continue
            if not target.exists():
                write_json_atomic(target, cand_data)
            else:
                local_data = load_json(target)
                local_sync = ""
                cand_sync = ""
                if isinstance(local_data, dict):
                    local_sync = str(
                        (local_data.get("meta") or {}).get("lastSuccessfulSync")
                        or local_data.get("lastSuccessfulSync")
                        or ""
                    )
                cand_sync = str(
                    (cand_data.get("meta") or {}).get("lastSuccessfulSync")
                    or cand_data.get("lastSuccessfulSync")
                    or ""
                )
                if cand_sync > local_sync:
                    write_json_atomic(target, cand_data)
            break

    return {
        "restored": restored_days > 0,
        "restoredDays": restored_days,
        "restoredPoints": restored_points,
    }


def persist_durable_hotspot_store(
    shard_root: Path,
    durable_store_dir: Path | None,
    regions: list[dict],
    output_path: Path | None = None,
    status_path: Path | None = None,
    national_status_path: Path | None = None,
) -> dict:
    """Persist merged multi-day FIRMS shards and metadata back to durable storage."""
    if durable_store_dir is None:
        return {"persisted": False, "persistedDays": 0, "persistedPoints": 0}

    hotspots_base = (
        durable_store_dir
        if durable_store_dir.name == "hotspots"
        else durable_store_dir / "hotspots"
    )
    persisted_days = 0
    persisted_points = 0
    for region_meta in regions:
        rid = region_meta["id"]
        src_dir = shard_root / rid
        if not src_dir.exists():
            continue
        dst_dir = hotspots_base / rid
        for src_file in sorted(src_dir.glob("*.json")):
            src_payload = load_json(src_file)
            if not isinstance(src_payload, dict):
                continue
            src_pts = src_payload.get("points") if isinstance(src_payload.get("points"), list) else []
            dst_file = dst_dir / src_file.name
            dst_payload = load_json(dst_file) if dst_file.exists() else {}
            dst_pts = dst_payload.get("points") if isinstance(dst_payload, dict) and isinstance(dst_payload.get("points"), list) else []
            merged_pts = merge_points_idempotent(dst_pts, src_pts)
            meta = dict(src_payload.get("meta") or {})
            meta["count"] = len(merged_pts)
            write_json_atomic(dst_file, {"meta": meta, "points": merged_pts})
            persisted_days += 1
            persisted_points += len(merged_pts)

    for src, target in [
        (shard_root / "manifest.json", hotspots_base / "manifest.json"),
        (shard_root / "history.json", hotspots_base / "history.json"),
        (national_status_path, hotspots_base / "status.json"),
        (output_path, durable_store_dir / "firms.json"),
        (status_path, durable_store_dir / "firms-status.json"),
    ]:
        if src is not None and src.exists():
            data = load_json(src)
            if isinstance(data, dict):
                write_json_atomic(target, data)

    return {
        "persisted": persisted_days > 0,
        "persistedDays": persisted_days,
        "persistedPoints": persisted_points,
    }


def write_hotspot_shards(
    points: list[dict],
    shard_root: Path,
    regions: list[dict],
    meta: dict,
    preserve_existing: bool = True,
    durable_store_dir: Path | None = None,
) -> dict:
    if preserve_existing and durable_store_dir is not None:
        restore_durable_hotspot_store(shard_root, durable_store_dir, regions)

    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)

    if preserve_existing and shard_root.exists():
        for region_meta in regions:
            rid = region_meta["id"]
            region_dir = shard_root / rid
            if not region_dir.exists():
                continue
            for existing_file in sorted(region_dir.glob("*.json")):
                existing_payload = load_json(existing_file)
                existing_pts = existing_payload.get("points") if isinstance(existing_payload, dict) else []
                if isinstance(existing_pts, list):
                    for ept in existing_pts:
                        if isinstance(ept, dict) and ept.get("date"):
                            ept_copy = dict(ept)
                            ept_copy.setdefault("region", rid)
                            grouped[(rid, str(ept_copy["date"]))].append(ept_copy)

    for point in points:
        grouped[(point["region"], point["date"])].append(point)

    all_dates_global = sorted({date for (_, date) in grouped})
    latest_global_date = all_dates_global[-1] if all_dates_global else None

    active_paths: set[Path] = set()
    region_manifest: dict[str, dict] = {}
    total_all_points = 0
    all_merged_points: list[dict] = []

    for region_meta in regions:
        region_id = region_meta["id"]
        region_dir = shard_root / region_id
        day_entries = []
        total = 0

        dates = sorted(
            (date for (region, date) in grouped if region == region_id),
            reverse=True,
        )
        for idx_d, date in enumerate(dates):
            day_points = merge_points_idempotent([], grouped[(region_id, date)])
            all_merged_points.extend(day_points)
            is_latest = (date == latest_global_date)
            has_subsequent = (idx_d > 0)
            day_summary = summarize_day_points(
                day_points,
                is_latest_global_date=is_latest,
                has_subsequent_date=has_subsequent,
            )
            path = region_dir / f"{date}.json"
            active_paths.add(path)
            payload = {
                "meta": {
                    "coverageId": COVERAGE_ID,
                    "region": region_id,
                    "date": date,
                    "count": len(day_points),
                    "lastSuccessfulSync": meta["lastSuccessfulSync"],
                    "oldestDetectionUtc": day_summary["oldestDetectionUtc"],
                    "newestDetectionUtc": day_summary["newestDetectionUtc"],
                    "byPlatform": day_summary["byPlatform"],
                    "byConfidence": day_summary["byConfidence"],
                    "completeness": day_summary["completeness"],
                    "validationStatus": day_summary["validationStatus"],
                    "pipelineVersion": PIPELINE_VERSION,
                },
                "points": day_points,
            }
            write_json_atomic(path, payload)
            day_entries.append(
                {
                    "date": date,
                    "url": f"data/hotspots/{region_id}/{date}.json",
                    "count": len(day_points),
                    "byPlatform": day_summary["byPlatform"],
                    "byConfidence": day_summary["byConfidence"],
                    "newestTimeUtc": day_summary["newestTimeUtc"],
                    "completeness": day_summary["completeness"],
                }
            )
            total += len(day_points)

        region_manifest[region_id] = {
            "label": region_meta["label"],
            "count": total,
            "days": day_entries,
        }
        total_all_points += total

    if not preserve_existing and shard_root.exists():
        for path in shard_root.glob("*/*.json"):
            if path not in active_paths:
                path.unlink()

    all_acquired = [
        dt for pt in all_merged_points if (dt := detection_datetime(pt)) is not None
    ]
    newest_utc = iso_utc(max(all_acquired)) if all_acquired else meta.get("newestDetectionUtc")
    oldest_utc = iso_utc(min(all_acquired)) if all_acquired else meta.get("oldestDetectionUtc")

    rolling_source_summary = source_observation_summary(points)
    rolling_source_counts = {
        platform: entry["count"] for platform, entry in rolling_source_summary.items()
    }

    manifest = {
        "meta": {
            "coverageId": COVERAGE_ID,
            "lastSuccessfulSync": meta["lastSuccessfulSync"],
            "newestDetectionUtc": newest_utc,
            "oldestDetectionUtc": oldest_utc,
            "platforms": meta["platforms"],
            "rollingWindowCount": len(points),
            "rollingWindowSourceCounts": rolling_source_counts,
            "historicalCount": total_all_points,
            "count": total_all_points,
            "pipelineVersion": PIPELINE_VERSION,
            "historyPreserved": bool(preserve_existing),
            "durableStoreActive": durable_store_dir is not None,
        },
        "regions": region_manifest,
    }
    write_json_atomic(shard_root / "manifest.json", manifest)
    if preserve_existing and durable_store_dir is not None:
        persist_durable_hotspot_store(shard_root, durable_store_dir, regions)
    return manifest


def status_payload(previous_meta: dict, error: str, coverage_id: str = COVERAGE_ID) -> dict:
    return {
        "coverageId": coverage_id,
        "pipelineVersion": PIPELINE_VERSION,
        "lastAttemptedSync": iso_utc(utc_now()),
        "lastSuccessfulSync": previous_meta.get("lastSuccessfulSync"),
        "pipelineStatus": "stale",
        "stale": True,
        "error": error,
        "previousDataPreserved": True,
    }


def healthy_status_payload(meta: dict, coverage_id: str | None = None) -> dict:
    return {
        "coverageId": coverage_id or meta.get("coverageId") or COVERAGE_ID,
        "pipelineVersion": PIPELINE_VERSION,
        "lastAttemptedSync": meta.get("lastSuccessfulSync"),
        "lastSuccessfulSync": meta.get("lastSuccessfulSync"),
        "newestDetectionUtc": meta.get("newestDetectionUtc"),
        "totalPoints": meta.get("count"),
        "sourceCounts": meta.get("sourceCounts"),
        "pipelineStatus": "healthy",
        "stale": False,
        "previousDataPreserved": False,
    }


def coverage_meta(
    points: list[dict],
    base_meta: dict,
    coverage_id: str,
    filter_description: str,
) -> dict:
    if not points:
        raise ValueError(f"cannot build {coverage_id} metadata from an empty point set")
    summary = source_observation_summary(points)
    acquired = [value for point in points if (value := detection_datetime(point)) is not None]
    meta = dict(base_meta)
    meta.update(
        {
            "coverageId": coverage_id,
            "parentCoverageId": COVERAGE_ID if coverage_id != COVERAGE_ID else None,
            "filter": filter_description,
            "sourceCounts": {
                platform: entry["count"]
                for platform, entry in summary.items()
            },
            "sourceObservations": {
                platform: {
                    "count": entry["count"],
                    "newestDetectionUtc": iso_utc(entry["newest"]),
                    "oldestDetectionUtc": iso_utc(entry["oldest"]),
                }
                for platform, entry in summary.items()
            },
            "newestDetectionUtc": iso_utc(max(acquired)),
            "oldestDetectionUtc": iso_utc(min(acquired)),
            "count": len(points),
        }
    )
    if meta.get("parentCoverageId") is None:
        meta.pop("parentCoverageId", None)
    return meta


def run(args: argparse.Namespace) -> int:
    output_path = Path(args.output)
    status_path = Path(args.status)
    boundary_path = Path(args.boundary)
    regions_path = Path(args.regions)
    shard_root = Path(args.shard_root)
    national_status_path = Path(args.national_status)
    archive_dir = Path(args.archive_dir) if args.archive_dir else None
    durable_arg = getattr(args, "durable_store_dir", None) or os.environ.get("FIRMS_HISTORY_STORE_DIR", "").strip()
    durable_store_dir = Path(durable_arg) if durable_arg else None

    try:
        regions_for_restore = load_regions(regions_path) if regions_path.exists() else [{"id": rid, "label": rid} for rid in REGION_ORDER]
    except Exception:
        regions_for_restore = [{"id": rid, "label": rid} for rid in REGION_ORDER]

    if durable_store_dir is not None:
        restore_durable_hotspot_store(
            shard_root,
            durable_store_dir,
            regions_for_restore,
            output_path=output_path,
            status_path=status_path,
            national_status_path=national_status_path,
        )

    legacy_previous_payload = load_json(output_path)
    legacy_previous_meta = (
        legacy_previous_payload.get("meta", {})
        if isinstance(legacy_previous_payload, dict)
        else {}
    )
    previous_manifest = load_json(shard_root / "manifest.json")
    previous_meta = (
        previous_manifest.get("meta", {})
        if isinstance(previous_manifest, dict)
        else {}
    )
    map_key = args.map_key or os.environ.get("FIRMS_MAP_KEY", "").strip()

    try:
        if not map_key:
            raise ValueError("FIRMS_MAP_KEY is not configured")

        raw_boundary, boundary_metadata = load_boundary_geometry(boundary_path)
        # Validate every position before centroid classification or envelope rejection.
        boundary_geometry = {"geometries": [
            prepare_polygon_index(geom) for geom in raw_boundary["geometries"]
        ]}
        region_geometries = {
            key: prepare_polygon_index(geom)
            for key, geom in build_region_geometries(raw_boundary).items()
        }
        regions = load_regions(regions_path)

        all_points: list[dict] = []
        source_urls: dict[str, str] = {}

        for source, platform in SOURCES:
            url = f"{API_ROOT}csv/{map_key}/{source}/{AREA}/5"
            source_urls[platform] = API_ROOT
            rows = fetch_csv(url)
            if not rows:
                raise ValueError(f"FIRMS returned no records for {platform}")
            normalized = [
                point
                for row in rows
                if (point := normalize_row(row, platform, boundary_geometry)) is not None
            ]
            if not normalized:
                raise ValueError(f"FIRMS returned no Indonesia records for {platform}")
            all_points.extend(normalized)

        unique: dict[str, dict] = {}
        for point in all_points:
            unique.setdefault(point["observationId"], point)

        points = sorted(
            unique.values(),
            key=lambda point: (
                point["date"],
                point["time"],
                point["platform"],
                point["lat"],
                point["lon"],
            ),
        )

        now = utc_now()
        source_summary = source_observation_summary(points)
        validate(points, previous_meta, source_summary, boundary_geometry, region_geometries, now)
        points = attach_regions(points, region_geometries)

        acquired = [value for point in points if (value := detection_datetime(point)) is not None]
        source_observations = {
            platform: {
                "count": entry["count"],
                "newestDetectionUtc": iso_utc(entry["newest"]),
                "oldestDetectionUtc": iso_utc(entry["oldest"]),
            }
            for platform, entry in source_summary.items()
        }

        meta = {
            "coverageId": COVERAGE_ID,
            "source": "NASA FIRMS NRT VIIRS",
            "url": API_ROOT,
            "platforms": [platform for _, platform in SOURCES],
            "fetched": now.date().isoformat(),
            "lastSuccessfulSync": iso_utc(now),
            "newestDetectionUtc": iso_utc(max(acquired)),
            "oldestDetectionUtc": iso_utc(min(acquired)),
            "filter": "Indonesia broad bbox + Natural Earth Indonesia country polygon point-in-polygon",
            "filterBoundary": boundary_metadata,
            "area": AREA,
            "sourceCounts": {platform: entry["count"] for platform, entry in source_summary.items()},
            "sourceObservations": source_observations,
            "count": len(points),
            "pipelineVersion": PIPELINE_VERSION,
            "pipelineStatus": "healthy",
            "stale": False,
        }
        payload = {"meta": meta, "points": points}

        write_hotspot_shards(
            points,
            shard_root,
            regions,
            meta,
            preserve_existing=True,
            durable_store_dir=durable_store_dir,
        )
        write_json_atomic(national_status_path, healthy_status_payload(meta))

        if archive_dir is not None:
            archive_path = (
                archive_dir
                / now.strftime("%Y")
                / now.strftime("%m")
                / f"{now.strftime('%d')}.json"
            )
            write_json_atomic(archive_path, payload)

        legacy_points = [point for point in points if point["region"] == "kalimantan"]
        legacy_meta = coverage_meta(
            legacy_points,
            meta,
            "kalimantan",
            "Kalimantan logical-region subset derived from the Indonesia FIRMS ingest",
        )
        legacy_payload = {"meta": legacy_meta, "points": legacy_points}
        write_json_atomic(output_path, legacy_payload)
        write_json_atomic(status_path, healthy_status_payload(legacy_meta, "kalimantan"))

        if durable_store_dir is not None:
            persist_durable_hotspot_store(
                shard_root,
                durable_store_dir,
                regions,
                output_path=output_path,
                status_path=status_path,
                national_status_path=national_status_path,
            )

        region_counts = {
            region["id"]: sum(
                1 for point in points if point["region"] == region["id"]
            )
            for region in regions
        }
        print(
            json.dumps(
                {
                    "status": "healthy",
                    "coverageId": COVERAGE_ID,
                    "count": len(points),
                    "legacyKalimantanCount": len(legacy_points),
                    "regions": region_counts,
                    "sources": source_urls,
                },
                ensure_ascii=False,
            )
        )
        return 0

    except (HTTPError, URLError, TimeoutError, ValueError, OSError, json.JSONDecodeError) as exc:
        write_json_atomic(
            national_status_path,
            status_payload(previous_meta, str(exc), COVERAGE_ID),
        )
        write_json_atomic(
            status_path,
            status_payload(legacy_previous_meta, str(exc), "kalimantan"),
        )
        print(
            json.dumps(
                {
                    "status": "stale",
                    "coverageId": COVERAGE_ID,
                    "error": str(exc),
                    "previousDataPreserved": True,
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-key", help="NASA FIRMS MAP_KEY; otherwise FIRMS_MAP_KEY")
    parser.add_argument("--output", default="data/firms.json")
    parser.add_argument("--status", default="data/firms-status.json")
    parser.add_argument("--boundary", default=str(DEFAULT_BOUNDARY))
    parser.add_argument("--regions", default=str(DEFAULT_REGIONS))
    parser.add_argument("--shard-root", default=str(DEFAULT_SHARD_ROOT))
    parser.add_argument("--national-status", default=str(DEFAULT_NATIONAL_STATUS))
    parser.add_argument(
        "--durable-store-dir",
        default=None,
        help="Durable history directory (or FIRMS_HISTORY_STORE_DIR) for persisting and restoring multi-day FIRMS shards across CI runs.",
    )
    parser.add_argument(
        "--archive-dir",
        default=None,
        help="Optional snapshot archive directory. Disabled by default for national-scale data.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
