import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from neo4j.exceptions import ServiceUnavailable
from psycopg.types.json import Jsonb

from corpus.lineage import clause_history, reviewed_sources
from corpus.lineage_catalog import SOURCES


PROVISO = "ugc-odl-online-3-a-i-proviso-1"
THRESHOLD = "ugc-odl-online-3-a-i-threshold"


class ClauseHistoryTest(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.sources = self.enterContext(patch("corpus.lineage.reviewed_sources"))
        self.enterContext(patch("corpus.lineage.connect_graph", return_value=nullcontext()))
        self.path = self.enterContext(patch("corpus.lineage.graph_path"))
        self.pinned = self.enterContext(patch("corpus.lineage_catalog.read_reviewed_revision"))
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

    def test_missing_latest_catalog_revision_is_visible_in_full_history(self):
        self._revisions(PROVISO, [(2021, 2024, 2020), (2020, 2021, None)])
        result = clause_history(self.connection, PROVISO)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertIn("missing or has unexpected reviewed revisions", " ".join(result["gaps"]))

    def test_graph_outage_keeps_known_source_evidence_visible(self):
        self._revisions(PROVISO, [(2020, 2021, None)])
        self.path.side_effect = ServiceUnavailable()
        result = clause_history(self.connection, PROVISO, 2020)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertEqual(result["revisions"][0]["first_year"], 2020)

    def test_catalog_only_history_still_requires_the_exact_predecessor_chain(self):
        self._revisions(PROVISO, [(2024, None, 2021), (2021, 2024, 2020), (2020, 2021, None)])
        result = clause_history(self.connection, PROVISO, 2024, verify_projection=False)
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["amendments"][0]["to"], f"{PROVISO}@2021")

        self._revisions(PROVISO, [(2024, None, 2020), (2021, 2024, 2020), (2020, 2021, None)])
        result = clause_history(self.connection, PROVISO, 2024, verify_projection=False)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertIsNone(result["applicable"])
        self.path.assert_not_called()

    def test_unverified_catalog_quote_is_withheld(self):
        self._revisions(THRESHOLD, [(2020, None, None)])
        self.connection.execute.return_value.fetchall.return_value[0]["evidence"] = {"quote": "private draft"}
        result = clause_history(self.connection, THRESHOLD, 2020)
        self.assertEqual(result["status"], "evidence_gap")
        self.assertEqual(result["revisions"], [])
        self.assertIsNone(result["applicable"])

    def _revisions(self, provision, periods):
        rows = [
            {
                "id": f"{provision}@{year}",
                "provision_id": provision,
                "edition_id": f"ugc-odl-online-{year}",
                "first_year": year,
                "end_year": end,
                "predecessor_id": f"{provision}@{previous}" if previous else None,
                "evidence": {"id": f"span-{year}"},
            }
            for year, end, previous in periods
        ]
        self.connection.execute.return_value.fetchall.return_value = rows
        canonical = {
            row["edition_id"]: (
                row["id"], provision, row["edition_id"], row["first_year"], row["end_year"],
                row["predecessor_id"], Jsonb(row["evidence"]),
            )
            for row in rows
        }
        self.pinned.side_effect = lambda edition, _provision: canonical[edition]
        self.path.return_value = [row["id"] for row in rows]


class ReviewedSourcesTest(unittest.TestCase):
    def test_corrupt_source_is_unavailable_even_when_the_path_exists(self):
        edition = "ugc-odl-online-2024"
        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = [
            {"edition_id": edition, "sha256": SOURCES[edition]["sha256"]},
        ]
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "source.pdf"
            path.write_bytes(b"%PDF-corrupt")
            with patch("corpus.lineage_catalog.source_path", return_value=path):
                self.assertEqual(reviewed_sources(connection, 2024), {})
