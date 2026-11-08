import unittest

from corpus.evaluate_search import score
from corpus.ranked_search import fuse


class FusionTest(unittest.TestCase):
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
