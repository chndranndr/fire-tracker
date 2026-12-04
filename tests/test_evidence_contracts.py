"""Evidence-layer contracts: real data passes, each known violation is caught."""

import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("evidence_contracts", ROOT / "scripts" / "evidence_contracts.py")
ec = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(ec)


def load(rel):
    with (ROOT / rel).open(encoding="utf-8") as handle:
        return json.load(handle)


class CheckedInDataTests(unittest.TestCase):
    def test_checked_in_data_satisfies_all_contracts(self):
        self.assertEqual(ec.check_all(), [])


class ViolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dossiers = load("data/dossiers/kalimantan.json")
        cls.boundaries = load("data/boundaries.geojson")
        cls.holdings = load("data/affiliated-land-holdings.json")
        cls.centroids = {d["id"]: d["centroid"] for d in cls.dossiers["dossiers"]}

    def dossier(self, did):
        doc = copy.deepcopy(self.dossiers)
        return doc, next(d for d in doc["dossiers"] if d["id"] == did)

    def assertCaught(self, errors, fragment):
        self.assertTrue(any(fragment in e for e in errors), f"{fragment!r} not in {errors}")

    def test_unsourced_political_tie_rejected(self):
        doc, d = self.dossier("bsg")
        d["control"] = {"group": "Rumoured Group", "persons": [{"id": "x", "name": "X"}]}
        d["uboStatus"] = "KNOWN"
        d.pop("politicalStatus", None)
        d["politicalTies"] = [{"personId": "x", "party": "P", "confidence": "rendah", "sources": []}]
        self.assertCaught(ec.check_dossiers(doc), "political tie needs a source id")

    def test_tie_source_must_resolve_to_dossier_source(self):
        doc, d = self.dossier("kideco")
        d["politicalTies"][0]["sources"] = ["src-made-up"]
        self.assertCaught(ec.check_dossiers(doc), "not defined in dossier sources")

    def test_homepage_only_citation_rejected(self):
        doc, d = self.dossier("kideco")
        d["sources"][0]["url"] = "https://www.kompas.id/"
        self.assertCaught(ec.check_dossiers(doc), "homepage-only")

    def test_confidence_enum(self):
        doc, d = self.dossier("kideco")
        d["politicalTies"][0]["confidence"] = "high"
        self.assertCaught(ec.check_dossiers(doc), "confidence")

    def test_unknown_ubo_cannot_name_a_group(self):
        doc, d = self.dossier("sum")
        d["control"]["group"] = "Speculative Group"
        self.assertCaught(ec.check_dossiers(doc), "uboStatus UNKNOWN but control.group")

    def test_empty_ties_require_unmapped_status(self):
        doc, d = self.dossier("sum")
        d.pop("politicalStatus")
        self.assertCaught(ec.check_dossiers(doc), "TIDAK TERPETAKAN")

    def test_kiani_gecko_caveat_is_mandatory(self):
        doc, d = self.dossier("kiani")
        d["caveats"] = [c for c in d["caveats"] if "Gecko" not in c]
        self.assertCaught(ec.check_dossiers(doc), "Gecko")

    def test_centroid_order_is_lat_lon(self):
        doc, d = self.dossier("sum")
        d["centroid"] = list(reversed(d["centroid"]))
        self.assertCaught(ec.check_dossiers(doc), "centroid")

    def test_legacy_mirror_must_match(self):
        doc, d = self.dossier("sum")
        d["name"] = "changed"
        self.assertTrue(ec.check_legacy_dossier_mirror(doc, self.dossiers))

    def test_dummy_box_around_centroid_rejected(self):
        doc = copy.deepcopy(self.boundaries)
        lat, lon = self.centroids["sum"]
        box = [[lon - 0.05, lat - 0.05], [lon + 0.05, lat - 0.05], [lon + 0.05, lat + 0.05],
               [lon - 0.05, lat + 0.05], [lon - 0.05, lat - 0.05]]
        doc["features"].append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [box]},
                                "properties": {"dossierId": "sum", "quality": "PERKIRAAN", "source": "x",
                                               "sourceUrl": "https://example.org/layer/1"}})
        self.assertCaught(ec.check_boundaries(doc, self.centroids), "dummy box")

    def test_boundary_needs_known_dossier_quality_and_url(self):
        doc = copy.deepcopy(self.boundaries)
        props = doc["features"][0]["properties"]
        props.update(dossierId="nope", quality="ESTIMATE", sourceUrl="")
        errors = ec.check_boundaries(doc, self.centroids)
        for fragment in ("dossierId", "quality", "sourceUrl"):
            self.assertCaught(errors, fragment)

    def test_boundary_coordinates_are_lon_lat(self):
        doc = copy.deepcopy(self.boundaries)
        geom = doc["features"][0]["geometry"]
        geom["coordinates"] = [[[lat, lon] for lon, lat, *_ in ring] for ring in geom["coordinates"]]
        self.assertCaught(ec.check_boundaries(doc, self.centroids), "lon/lat order")

    def test_land_holdings_stay_out_of_concession_claim_layer(self):
        doc = copy.deepcopy(self.holdings)
        doc["holdings"][0]["walhiHotspots"] = 10
        self.assertCaught(ec.check_land_holdings(doc), "walhiHotspots")


class PublicationPolicyTests(unittest.TestCase):
    """ADR 006: hourly FIRMS shards ship via the Pages artifact, never as commits to main."""

    def test_firms_workflow_only_pushes_history_branch(self):
        text = (ROOT / ".github/workflows/firms-nrt.yml").read_text(encoding="utf-8")
        pushes = [line.strip() for line in text.splitlines() if "git push" in line]
        self.assertTrue(pushes)
        for line in pushes:
            self.assertIn("firms-history-data", line, line)
            self.assertNotIn("main", line, line)


if __name__ == "__main__":
    unittest.main()
