import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from neo4j.exceptions import ServiceUnavailable

from corpus.lineage import clause_history


PROVISO = "ugc-odl-online-3-a-i-proviso-1"
THRESHOLD = "ugc-odl-online-3-a-i-threshold"


class ClauseHistoryTest(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.sources = self.enterContext(patch("corpus.lineage.reviewed_sources"))
        self.enterContext(patch("corpus.lineage.connect_graph", return_value=nullcontext()))
        self.path = self.enterContext(patch("corpus.lineage.graph_path"))
        self.sources.return_value = {
            f"ugc-odl-online-{year}": {"edition_id": f"ugc-odl-online-{year}"}
            for year in (2020, 2021, 2022, 2024)
        }

    def test_historical_lookup_uses_2021_amendment(self):
        self._revisions(PROVISO, [(2021, 2024, 2020), (2020, 2021, None)])
        result = clause_history(self.connection, PROVISO, 2023)
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["applicable"]["source"]["edition_id"], "ugc-odl-online-2021")
        self.assertEqual(result["amendments"][0]["to"], f"{PROVISO}@2020")

    def test_unchanged_threshold_keeps_original_wording(self):
        self._revisions(THRESHOLD, [(2020, None, None)])
        result = clause_history(self.connection, THRESHOLD, 2024)
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["applicable"]["first_year"], 2020)
        self.assertEqual(result["amendments"], [])

    def test_withheld_edition_cannot_extend_expired_wording(self):
        del self.sources.return_value["ugc-odl-online-2024"]
        self._revisions(PROVISO, [(2021, 2024, 2020), (2020, 2021, None)])
        result = clause_history(self.connection, PROVISO, 2024)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertIsNone(result["applicable"])
        self.assertIn("Reviewed source unavailable: ugc-odl-online-2024.", result["gaps"])

    def test_missing_graph_edge_prevents_temporal_answer(self):
        self._revisions(PROVISO, [(2024, None, 2021), (2021, 2024, 2020), (2020, 2021, None)])
        self.path.return_value = [f"{PROVISO}@2024"]
        result = clause_history(self.connection, PROVISO, 2024)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertIsNone(result["applicable"])
        self.assertEqual(result["amendments"], [])

    def test_graph_outage_keeps_known_source_evidence_visible(self):
        self._revisions(PROVISO, [(2020, 2021, None)])
        self.path.side_effect = ServiceUnavailable()
        result = clause_history(self.connection, PROVISO, 2020)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertEqual(result["revisions"][0]["first_year"], 2020)

    def _revisions(self, provision, periods):
        rows = [
            {
                "id": f"{provision}@{year}",
                "edition_id": f"ugc-odl-online-{year}",
                "first_year": year,
                "end_year": end,
                "predecessor_id": f"{provision}@{previous}" if previous else None,
                "evidence": {"id": f"span-{year}"},
            }
            for year, end, previous in periods
        ]
        self.connection.execute.return_value.fetchall.return_value = rows
        self.path.return_value = [row["id"] for row in rows]
