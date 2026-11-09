import unittest
from unittest.mock import Mock, patch

from psycopg import OperationalError

from corpus.investigation import investigate
from corpus.investigation_run import DEADLINE_DETAIL, MAX_TOOL_CALLS, InvestigationRun
from corpus.investigation_tools import InvestigationCitation, ToolResult


PROVISION = "ugc-odl-online-3-a-i-proviso-1"
CHANGE = "How did Regulation 3(A)(i), first proviso change in 2024?"
DIRECT = "Show Regulation 3(A)(i), first proviso in 2024"


def reviewed(year, predecessor=None):
    return ToolResult(
        status="supported", detail="Reviewed wording",
        citation=InvestigationCitation(
            id=f"span-{year}", quote=f"Original wording from {year}", locator="Section 2",
            source_path=f"/public-{year}", revision_id=f"{PROVISION}@{year}", first_year=year,
        ),
        predecessor_id=f"{PROVISION}@{predecessor}" if predecessor else None,
    )


class InvestigationTest(unittest.TestCase):
    def setUp(self):
        self.resolve = self.enterContext(patch("corpus.investigation.resolve_provision"))

    def test_change_follows_the_verified_predecessor_once(self):
        self.resolve.side_effect = [reviewed(2024, 2021), reviewed(2021, 2020)]
        result = investigate(CHANGE)
        self.assertEqual(result.status, "supported")
        self.assertEqual([citation.id for citation in result.citations], ["span-2024", "span-2021"])
        self.assertEqual([call.args[0].academic_year for call in self.resolve.call_args_list], [2024, 2023])
        self.assertIn("replaced", result.detail)

    def test_direct_lookup_skips_the_graph_and_generator(self):
        self.resolve.return_value = reviewed(2024, 2021)
        with patch("corpus.investigation.change_graph.invoke", side_effect=AssertionError("graph used")), \
             patch("corpus.answer._generate", side_effect=AssertionError("generation used")):
            result = investigate(DIRECT)
            self.assertEqual(result.status, "supported")
            self.assertEqual([citation.id for citation in result.citations], ["span-2024"])
            self.resolve.assert_called_once()
            with patch("corpus.investigation.resolve_identifier", return_value=reviewed(2020)) as identifier:
                self.assertEqual(investigate("1-1/2020 (DEB-I)").status, "supported")
                identifier.assert_called_once()

    def test_current_gap_stops_without_citing_or_following(self):
        self.resolve.return_value = ToolResult(
            status="evidence_gap", detail="The current source is missing", gaps=["Missing source"],
            citation=reviewed(2024).citation, predecessor_id=f"{PROVISION}@2021",
        )
        result = investigate(CHANGE)
        self.assertEqual(result.status, "evidence_gap")
        self.assertEqual(result.gaps, ["Missing source"])
        self.assertEqual(result.citations, [])
        self.resolve.assert_called_once()

    def test_missing_or_wrong_predecessor_keeps_only_current_evidence(self):
        for previous in (reviewed(2020), ToolResult(status="evidence_gap", detail="Missing old source")):
            with self.subTest(previous=previous.status):
                self.resolve.side_effect = [reviewed(2024, 2021), previous]
                result = investigate(CHANGE)
                self.assertEqual(result.status, "partial")
                self.assertEqual([citation.id for citation in result.citations], ["span-2024"])
                self.assertEqual(len(result.gaps), 1)

    def test_unchanged_wording_and_ambiguous_question_skip_follow_up(self):
        self.resolve.return_value = reviewed(2021, 2020)
        self.assertIn("stayed the same", investigate(CHANGE).detail)
        self.assertEqual(investigate("What changed in the first proviso in 2024?").status, "clarification")
        self.resolve.assert_called_once()

    def test_dependency_failures_are_terminal_or_partial(self):
        self.resolve.side_effect = OperationalError("sensitive connection details")
        result = investigate(CHANGE)
        self.assertEqual(result.status, "dependency_error")
        self.assertNotIn("sensitive", result.detail)
        self.resolve.assert_called_once()

        self.resolve.side_effect = [reviewed(2024, 2021), OperationalError("sensitive connection details")]
        result = investigate(CHANGE)
        self.assertEqual(result.status, "partial")
        self.assertEqual([citation.id for citation in result.citations], ["span-2024"])
        self.assertNotIn("sensitive", " ".join(result.gaps))

    def test_expired_tool_result_never_starts_a_follow_up(self):
        self.resolve.return_value = reviewed(2024, 2021)
        with patch("corpus.investigation_run.monotonic", side_effect=[0, 1, 20]):
            result = investigate(CHANGE, InvestigationRun())
        self.assertEqual(result.detail, DEADLINE_DETAIL)
        self.assertEqual(result.citations, [])
        self.resolve.assert_called_once()

    def test_tool_budget_blocks_the_seventh_call(self):
        run = InvestigationRun()
        tool = Mock(return_value=reviewed(2024))
        for _ in range(MAX_TOOL_CALLS):
            self.assertEqual(run.call("applicable", tool, None).status, "supported")
        self.assertIn("tool-call limit", run.call("applicable", tool, None).detail)
        self.assertEqual(tool.call_count, MAX_TOOL_CALLS)
