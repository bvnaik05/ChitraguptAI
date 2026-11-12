import unittest
from unittest.mock import Mock, patch

from corpus.review import NotificationEvidence
from corpus.search import lookup_identifier
from corpus.search_index import _rebuild, keyword_search, page_passages, rebuild
from corpus.search_terms import expand_query, policy_terms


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
    def test_hindi_policy_terms_expand_without_losing_the_original_query(self):
        question = "तृतीय पक्ष का शैक्षणिक ऑडिट कब होता है?"
        self.assertEqual(policy_terms(question), ["academic audit", "third party academic audit"])
        self.assertTrue(expand_query(question).startswith(question))
        self.assertEqual(expand_query("academic audit"), "academic audit")
        self.assertEqual(policy_terms("प्रवेश कार्यालय कैसे पहुंचें?"), [])
        self.assertEqual(policy_terms("डिजिटल पहुँच के मानक"), ["accessibility standards"])

    @patch("corpus.search_index.opensearch", return_value={"timed_out": False, "hits": {"hits": []}})
    def test_keyword_search_boosts_recognized_policy_phrases(self, request):
        keyword_search("छात्रों की शिकायतें", 5)
        body = request.call_args.args[2]
        clauses = body["query"]["bool"]
        self.assertEqual(body["sort"], ["_score", "page", "start", "sha256"])
        self.assertIn("छात्रों की शिकायतें", clauses["must"][0]["match"]["text"])
        self.assertEqual(clauses["should"][0]["match_phrase"]["text"]["query"], "grievance redress mechanism")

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


class RebuildTest(unittest.TestCase):
    @patch("corpus.search_index.connect")
    @patch("corpus.search_index._rebuild")
    def test_a_second_rebuild_cannot_start_while_the_lock_is_held(self, build, connect):
        connection = connect.return_value.__enter__.return_value
        connection.execute.return_value.fetchone.return_value = {"acquired": False}
        with self.assertRaisesRegex(OSError, "already running"):
            rebuild()
        build.assert_not_called()

    @patch("corpus.search_index._publish")
    @patch("corpus.search_index.opensearch")
    @patch("corpus.search_index._index_passages")
    @patch("corpus.search_index._create_index")
    @patch("corpus.search_index.read_native_snapshot")
    @patch("corpus.search_index.public_native_run")
    def test_old_snapshot_does_not_publish_after_a_new_extraction(self, get_run, read, _create, _index, _search, publish):
        get_run.side_effect = [{"id": "old", "parser_version": "test"}, {"id": "new"}]
        read.return_value = (b"snapshot", [{"page": 1, "text": "policy"}])
        with self.assertRaisesRegex(OSError, "newer extraction"):
            _rebuild(Mock(), False)
        publish.assert_not_called()
