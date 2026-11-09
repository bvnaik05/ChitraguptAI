import unittest
from unittest.mock import patch

from corpus.evaluate_pilot import evaluate
from corpus.local_service import LocalServiceHTTPError


class PilotEvaluationTest(unittest.TestCase):
    def test_outage_still_reports_cases_without_a_latency_pass(self):
        with (
            patch("corpus.evaluate_pilot.request_json", side_effect=LocalServiceHTTPError(8000, 503)),
            patch("corpus.evaluate_pilot.active_snapshot", side_effect=OSError),
        ):
            report = evaluate(8000)

        self.assertEqual(report["total"], 24)
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["search"]["status"], "dependency_error")
        self.assertTrue(all(case["http_status"] == 503 for case in report["cases"]))
        self.assertTrue(all(row["p95_seconds"] is None for row in report["latency"].values()))
        self.assertFalse(any(row["within_budget"] for row in report["latency"].values()))
