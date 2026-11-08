import unittest
from unittest.mock import Mock, patch

from corpus.review import NotificationEvidence
from corpus.search import lookup_identifier
from corpus.search_index import keyword_search, page_passages


class IdentifierTest(unittest.TestCase):
    def setUp(self):
        self.connection = Mock()
        self.connection.execute.return_value.fetchone.return_value = {
            "notification_number": "1-1/2020 (DEB-I)"
        }
        self.connection.execute.return_value.fetchall.return_value = []

    @patch("corpus.search.notification_evidence")
    def test_exact_number_links_to_its_evidence(self, evidence):
        self.connection.execute.return_value.fetchall.return_value = [{"id": "run-id"}]
        self.connection.execute.return_value.fetchone.side_effect = [
            {"notification_number": "1-1/2020 (DEB-I)"}, None,
        ]
        evidence.return_value = NotificationEvidence(value="1-1/2020(DEB-I)", page=56, start=0, end=15)
        result = lookup_identifier(self.connection, " 1-1/2020(deb-i) ")
        self.assertTrue(result["page_url"].endswith("?page=56"))
        self.assertEqual(result["review_state"], "pending")

    @patch("corpus.search.notification_evidence")
    def test_rejected_notification_remains_searchable_without_evidence(self, evidence):
        self.connection.execute.return_value.fetchall.return_value = [{"id": "run-id"}]
        self.connection.execute.return_value.fetchone.side_effect = [
            {"notification_number": "1-1/2020 (DEB-I)"}, {"decision": "rejected"},
        ]
        result = lookup_identifier(self.connection, "1-1/2020 (DEB-I)")
        self.assertEqual(result["review_state"], "rejected")
        self.assertIsNone(result["evidence"])
        evidence.assert_not_called()

    def test_partial_and_different_numbers_are_not_matches(self):
        for query in ("1-1/2020", "1-10/2020 (DEB-I)", "Find 1-1/2020 (DEB-I)"):
            with self.subTest(query=query):
                self.assertIsNone(lookup_identifier(self.connection, query))


class PassageTest(unittest.TestCase):
    @patch("corpus.search_index.opensearch", return_value={"timed_out": False, "hits": {}})
    def test_invalid_search_response_is_a_dependency_failure(self, _request):
        with self.assertRaisesRegex(OSError, "invalid passages"):
            keyword_search("question", 5)

    def test_passages_preserve_source_offsets_and_overlap(self):
        text = "प्रवेश distance learning " * 80
        pages = [{"page": 5, "text": ""}, {"page": 6, "text": text}]
        passages = list(page_passages(pages))
        self.assertEqual(passages, list(page_passages(pages)))
        self.assertGreater(len(passages), 1)
        self.assertEqual(passages[0][1]["start"], 0)
        self.assertEqual(passages[-1][1]["end"], len(text))
        for (_, first), (_, second) in zip(passages, passages[1:]):
            self.assertEqual(first["end"] - second["start"], 200)
        for _, passage in passages:
            self.assertEqual(passage["page"], 6)
            self.assertEqual(passage["text"], text[passage["start"]:passage["end"]])
