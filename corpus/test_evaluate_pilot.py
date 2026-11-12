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

    def test_search_report_requires_the_same_snapshot_before_and_after_requests(self):
        initial = ("public-original", {"extraction_id": "first"})
        for current, status in (
            (initial, None),
            (("public-rebuilt", initial[1]), "snapshot_changed"),
            ((initial[0], {"extraction_id": "second"}), "snapshot_changed"),
            (OSError(), "dependency_error"),
        ):
            with (
                self.subTest(current=current),
                patch("corpus.evaluate_pilot.active_snapshot", side_effect=[initial, current]) as lookup,
                patch("corpus.evaluate_pilot.opensearch", side_effect=[{"version": {"number": "test"}}, {"count": 392}]),
                patch("corpus.evaluate_pilot._request_case") as request,
            ):
                def check_request_order(*args):
                    self.assertEqual(lookup.call_count, 1)
                    return {"passed": True}

                request.side_effect = check_request_order
                report = evaluate(8000)
                self.assertEqual(lookup.call_count, 2)
                self.assertEqual(report["search"]["index"], initial[0])
                self.assertEqual(report["search"]["snapshot"], initial[1])
                self.assertEqual(report["search"].get("status"), status)
