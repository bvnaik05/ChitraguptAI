import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from corpus.lineage_catalog import SOURCES
from corpus.lineage_impact import amendment_impact


EDITION = "ugc-odl-online-2024"


class ImpactTest(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.sources = self.enterContext(patch("corpus.lineage_impact.reviewed_sources"))
        self.sources.return_value = {edition: {"edition_id": edition} for edition in SOURCES}
        self.enterContext(patch("corpus.lineage_impact.connect_graph", return_value=nullcontext()))
        self.links = self.enterContext(patch("corpus.lineage_impact.graph_impact"))
        self.pinned = self.enterContext(patch("corpus.lineage_impact.matches_reviewed_revision", return_value=True))
        self.revisions = [
            {
                "id": item["provision"] + "@2024",
                "provision_id": item["provision"],
                "predecessor_id": item["provision"] + "@2021",
                "prior_edition": "ugc-odl-online-2021",
                "evidence": {"locator": item["locator"]},
            }
            for item in SOURCES[EDITION]["revisions"]
        ]
        self.dependency = {
            "policy_id": "synthetic-odl-admissions",
            "provision_id": self.revisions[0]["provision_id"],
        }
        self.links.return_value = {
            (row["id"], row["predecessor_id"], self.dependency["policy_id"] if index == 0 else None)
            for index, row in enumerate(self.revisions)
        }
        self.connection.execute.return_value.fetchall.side_effect = [self.revisions, [self.dependency]]

    def test_impact_matches_replacements_and_only_the_verified_dependency(self):
        result = amendment_impact(self.connection, EDITION)
        self.assertEqual(result["status"], "supported")
        self.assertEqual(len(result["changes"]), 3)
        self.assertEqual(result["changes"][0]["dependents"], [self.dependency])
        self.assertTrue(all(not change["dependents"] for change in result["changes"][1:]))

    def test_missing_dependency_reports_gap(self):
        first = self.revisions[0]
        self.links.return_value.remove((first["id"], first["predecessor_id"], self.dependency["policy_id"]))
        self.links.return_value.add((first["id"], first["predecessor_id"], None))
        result = amendment_impact(self.connection, EDITION)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertEqual(result["changes"], [])

    def test_unverified_revision_cannot_reach_impact_response(self):
        self.pinned.return_value = False
        result = amendment_impact(self.connection, EDITION)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertEqual(result["changes"], [])
        self.links.assert_not_called()
