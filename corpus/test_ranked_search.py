import unittest
from unittest.mock import Mock, patch

from corpus.evaluate_search import _evaluate_case, score
from corpus.ranked_search import fuse, ranked_search
from corpus.search import PUBLIC_CHECKSUM


class FusionTest(unittest.TestCase):
    def test_fusion_uses_canonical_ids_before_deduplication(self):
        hits = [
            {"id": "duplicate", "sha256": PUBLIC_CHECKSUM, "page": 1, "start": 0, "end": 5, "text": "first"},
            {"id": "duplicate", "sha256": PUBLIC_CHECKSUM, "page": 1, "start": 6, "end": 12, "text": "second"},
        ]
        with (
            patch("corpus.ranked_search.dense_snapshot", return_value=("active", {})),
            patch("corpus.ranked_search.parallel_search", return_value=(hits[:1], hits[1:])),
            patch("corpus.ranked_search.connect"),
            patch("corpus.ranked_search.indexed_pages", return_value=[{"page": 1, "text": "first second"}]),
        ):
            ranked = ranked_search("test", 5, "hybrid")
        self.assertEqual({hit["text"] for hit in ranked}, {"first", "second"})

    def test_projection_text_and_ids_are_checked_before_reranking(self):
        candidate = {
            "id": "private-id", "sha256": PUBLIC_CHECKSUM, "page": 1, "start": 0, "end": 6,
            "text": "secret", "path": "/private/document.pdf",
        }
        with (
            patch("corpus.ranked_search.dense_snapshot", return_value=("active", {})),
            patch("corpus.ranked_search.parallel_search", return_value=([candidate], [])),
            patch("corpus.ranked_search.connect"),
            patch("corpus.ranked_search.indexed_pages", return_value=[{"page": 1, "text": "public"}]),
            patch("corpus.ranked_search.rerank", side_effect=lambda _query, passages: passages) as rerank,
        ):
            with self.assertRaises(OSError):
                ranked_search("public", 5, "reranked")
            rerank.assert_not_called()
            candidate["text"] = "public"
            hits = ranked_search("public", 5, "reranked")
            self.assertEqual(hits[0]["text"], "public")
            self.assertTrue(hits[0]["id"].startswith(PUBLIC_CHECKSUM))
            self.assertNotIn("path", hits[0])

    def test_fusion_promotes_shared_hits_and_keeps_unique_hits(self):
        keyword = [{"id": "keyword"}, {"id": "both"}]
        dense = [{"id": "dense"}, {"id": "both"}]
        self.assertEqual([hit["id"] for hit in fuse(keyword, dense, 3)], ["both", "dense", "keyword"])
        self.assertEqual(fuse(keyword, [], 1), keyword[:1])

    def test_evaluation_requires_the_right_page_and_all_evidence_terms(self):
        hits = [
            {"page": 59, "text": "minimum 70 per cent maximum 30 per cent"},
            {"page": 76, "text": "minimum 70 per cent"},
            {"page": 76, "text": "Minimum 70 per cent\r\nMaximum 30 per cent"},
        ]
        evidence = [{"page": 76, "terms": ["minimum 70 per cent", "maximum 30 per cent"]}]
        self.assertEqual(score(hits, evidence), [3])

    @patch("corpus.evaluate_search.parallel_search")
    @patch("corpus.evaluate_search.lookup_identifier", return_value=None)
    @patch("corpus.evaluate_search.keyword_search", return_value=[])
    def test_keyword_baseline_can_run_without_models(self, keyword, _exact, parallel):
        case = {"id": "gap", "group": "missing", "query": "Question", "evidence": []}
        result = _evaluate_case(Mock(), case, "public-index", bm25_only=True)
        self.assertEqual(result["candidate_counts"], {"bm25": 0})
        keyword.assert_called_once_with("Question", 5, "public-index")
        parallel.assert_not_called()
