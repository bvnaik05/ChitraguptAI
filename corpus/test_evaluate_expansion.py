import json
import unittest
from unittest.mock import patch

from corpus.evaluate_expansion import FIXTURE, _load_questions, _run_question
from corpus.expansion_corpus import MANIFEST, ExpansionSource, load_sources
from corpus.search_index import page_passages, temporary_keyword_index


class ExpansionEvaluationTest(unittest.TestCase):
    def test_committed_corpus_and_question_counts(self):
        sources = load_sources(MANIFEST.read_bytes())
        questions = json.loads(FIXTURE.read_bytes())
        families = {source.id: source.family for source in sources}
        self.assertGreaterEqual(len(sources), 50)
        self.assertGreaterEqual(len({question["id"] for question in questions}), 100)
        self.assertEqual(len({families[case["evidence"][0]["source"]] for case in questions}), 3)

    def test_rank_requires_the_correct_document_page_and_original_text(self):
        source = ExpansionSource(id="policy", family="distance-learning", title="Policy",
                                 url="https://www.ugc.gov.in/policy.pdf", sha256="a" * 64)
        wrong_checksum = "b" * 64
        page = {"page": 2, "text": "a shared policy sentence"}
        correct, = page_passages([page], checksum=source.sha256)
        wrong, = page_passages([page], checksum=wrong_checksum)
        wrong_page, = page_passages([{**page, "page": 1}], checksum=source.sha256)
        fixture = json.dumps([{"id": "question", "question": "What does this policy say?",
                              "group": "paraphrase", "evidence": [
                                  {"source": source.id, "page": 2, "terms": ["policy sentence"]},
                              ]}])
        case, = _load_questions(fixture, {source.id: source}, {source.id: [correct]})
        by_checksum = {source.sha256: {1: page["text"], 2: page["text"]}, wrong_checksum: {2: page["text"]}}
        hits = [wrong[1], wrong_page[1], correct[1]]
        with patch("corpus.evaluate_expansion.keyword_search", return_value=hits) as search:
            self.assertEqual(_run_question(case, "index", by_checksum)["ranks"], [3])
            self.assertEqual(search.call_args.kwargs["checksums"], list(by_checksum))
            search.return_value = [{**correct[1], "text": "tampered policy sentence"}]
            with self.assertRaisesRegex(OSError, "does not match"):
                _run_question(case, "index", by_checksum)

    @patch("corpus.search_index.opensearch")
    def test_benchmark_removes_its_index_when_indexing_fails(self, search):
        search.side_effect = [{"acknowledged": True}, {"errors": True}, {"acknowledged": True}]
        with self.assertRaisesRegex(OSError, "failed to index"), temporary_keyword_index([("id", {})]):
            self.fail("A failed build must leave search unavailable.")
        create, bulk, cleanup = [call.args for call in search.call_args_list]
        self.assertTrue(create[0].startswith("/chitragupt-benchmark-"))
        self.assertEqual(bulk[:2], (create[0] + "/_bulk", "POST"))
        self.assertEqual(cleanup, (create[0], "DELETE"))
