import unittest
from contextlib import nullcontext
from unittest.mock import patch

from psycopg import OperationalError

from corpus.dependent_policy_review import evaluate_amendment
from corpus.investigation_tools import InvestigationCitation, ProvisionLookup, ToolResult


EDITION = "ugc-odl-online-2024"
PROVISO = "ugc-odl-online-3-a-i-proviso-1"
PRIOR = f"{PROVISO}@2021"
CURRENT = f"{PROVISO}@2024"


class DependentPolicyReviewTest(unittest.TestCase):
    def setUp(self):
        self.connect = self.enterContext(patch("corpus.dependent_policy_review.connect", return_value=nullcontext()))
        self.impact = self.enterContext(patch("corpus.dependent_policy_review.amendment_impact"))
        self.resolve = self.enterContext(patch("corpus.compare_provisions.resolve_provision"))
        self.policy = {
            "policy_id": "synthetic-odl-admissions", "policy": "Sample admissions policy",
            "evidence": "The admissions office checks the first proviso for each intake.",
        }
        self.change = {
            "provision_id": PROVISO, "predecessor_id": PRIOR, "revision_id": CURRENT,
            "dependents": [self.policy],
        }
        self.impact.return_value = {
            "status": "supported", "gaps": [],
            "changes": [self.change, {"provision_id": "ugc-odl-online-3-b-a-proviso-2", "dependents": []}],
        }
        self.prior = reviewed(PRIOR, 2021)
        self.current = reviewed(CURRENT, 2024, PRIOR)
        self.resolve.side_effect = [self.prior, self.current]

    def test_routes_only_the_affected_policy_and_keeps_both_sources(self):
        result = evaluate_amendment(EDITION)
        self.assertEqual(result.status, "review_required")
        self.assertEqual(result.rule_version, "dependent-policy@1")
        finding, = result.findings
        self.assertEqual((finding.revision_id, finding.policy_id), (CURRENT, self.policy["policy_id"]))
        self.assertEqual(finding.dependency_evidence, self.policy["evidence"])
        self.assertEqual(finding.comparison.left.evidence.citation, self.prior.citation)
        self.assertEqual(finding.comparison.right.evidence.citation, self.current.citation)
        self.resolve.assert_any_call(ProvisionLookup(provision_id=PROVISO, academic_year=2023), verify_projection=True)
        self.resolve.assert_any_call(ProvisionLookup(provision_id=PROVISO, academic_year=2024), verify_projection=True)
        self.assertEqual(self.resolve.call_count, 2)

    def test_verified_changes_without_dependents_have_no_findings(self):
        self.change["dependents"] = []
        result = evaluate_amendment(EDITION)
        self.assertEqual(result.status, "no_findings")
        self.assertEqual(result.findings, [])
        self.resolve.assert_not_called()

    def test_missing_dependency_link_stops_before_comparing_wording(self):
        self.impact.return_value.update(status="evidence_gap", gaps=["Missing impact link."])
        result = evaluate_amendment(EDITION)
        self.assertEqual((result.status, result.findings, result.gaps), ("evidence_gap", [], ["Missing impact link."]))
        self.resolve.assert_not_called()

    def test_missing_wording_or_mismatched_predecessor_blocks_the_finding(self):
        for current in (
            ToolResult(status="evidence_gap", detail="Source span unavailable."),
            reviewed(CURRENT, 2024, predecessor=f"{PROVISO}@2020"),
        ):
            with self.subTest(current=current):
                self.resolve.side_effect = [self.prior, current]
                result = evaluate_amendment(EDITION)
                self.assertEqual(result.status, "evidence_gap")
                self.assertEqual(result.findings, [])
                self.assertTrue(result.gaps)

    def test_reports_catalog_failure_and_rejects_unlisted_edition(self):
        with self.assertRaises(ValueError):
            evaluate_amendment("private-edition")
        self.connect.assert_not_called()
        self.connect.side_effect = OperationalError("Test catalog outage.")
        result = evaluate_amendment(EDITION)
        self.assertEqual(result.status, "dependency_error")
        self.assertEqual(result.findings, [])
        self.impact.assert_not_called()


def reviewed(revision_id, year, predecessor=None):
    return ToolResult(
        status="supported", detail="Reviewed wording.", predecessor_id=predecessor,
        citation=InvestigationCitation(
            id=f"span:{revision_id}", quote="Reviewed wording.", locator="Regulation 3",
            source_path="/lineage/sources/pinned", revision_id=revision_id, first_year=year,
        ),
    )
