import unittest
from unittest.mock import patch

from psycopg import OperationalError

from corpus.compare_provisions import compare_provisions
from corpus.investigation_tools import InvestigationCitation, ProvisionLookup, ToolResult


PROVISO = "ugc-odl-online-3-a-i-proviso-1"
THRESHOLD = "ugc-odl-online-3-a-i-threshold"


@patch("corpus.compare_provisions.resolve_provision")
class ProvisionComparisonTest(unittest.TestCase):
    def test_succession_keeps_both_citations_in_request_order(self, resolve):
        recent, prior = reviewed(PROVISO, 2024), reviewed(PROVISO, 2020)
        resolve.side_effect = [recent, prior]
        left, right = lookup(PROVISO, 2024), lookup(PROVISO, 2020)

        result = compare_provisions(left, right)

        self.assertEqual(result.disposition, "succession")
        self.assertEqual((result.left.scope, result.right.scope), (left, right))
        self.assertEqual((result.left.evidence.citation, result.right.evidence.citation),
                         (recent.citation, prior.citation))

    def test_unchanged_revision_can_cover_two_years(self, resolve):
        resolve.return_value = reviewed(THRESHOLD, 2020)
        result = compare_provisions(lookup(THRESHOLD, 2020), lookup(THRESHOLD, 2024))
        self.assertEqual(result.disposition, "same_revision")
        self.assertEqual(resolve.call_count, 2)

    def test_two_clauses_are_distinct_even_in_the_same_year(self, resolve):
        resolve.side_effect = [reviewed(THRESHOLD, 2020), reviewed(PROVISO, 2024)]
        result = compare_provisions(lookup(THRESHOLD, 2024), lookup(PROVISO, 2024))
        self.assertEqual(result.disposition, "different_provisions")

    def test_a_gap_or_dependency_failure_preserves_the_other_citation(self, resolve):
        verified = reviewed(PROVISO, 2021)
        for missing, expected in (
            (ToolResult(status="evidence_gap", detail="Missing edge."), "evidence_gap"),
            (ToolResult(status="supported", detail="Missing citation."), "evidence_gap"),
            (OperationalError("Database unavailable."), "dependency_error"),
        ):
            with self.subTest(expected=expected, missing=missing):
                resolve.side_effect = [missing, verified]
                result = compare_provisions(lookup(PROVISO, 2024), lookup(PROVISO, 2021))
                self.assertEqual(result.disposition, expected)
                self.assertIsNone(result.left.evidence.citation)
                self.assertEqual(result.right.evidence.citation, verified.citation)

    def test_identical_requests_use_one_lookup(self, resolve):
        resolve.return_value = reviewed(PROVISO, 2024)
        scope = lookup(PROVISO, 2024)
        self.assertEqual(compare_provisions(scope, scope).disposition, "same_revision")
        resolve.assert_called_once_with(scope, verify_projection=True)


def lookup(provision_id, year):
    return ProvisionLookup(provision_id=provision_id, academic_year=year)


def reviewed(provision_id, first_year):
    revision_id = f"{provision_id}@{first_year}"
    return ToolResult(
        status="supported", detail="Reviewed wording.",
        citation=InvestigationCitation(
            id=f"span:{revision_id}", quote="Reviewed wording.", locator="Regulation 3",
            source_path="/lineage/sources/pinned", revision_id=revision_id, first_year=first_year,
        ),
    )
