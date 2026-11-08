import unittest

from corpus.ranked_search import fuse


class FusionTest(unittest.TestCase):
    def test_fusion_promotes_shared_hits_and_keeps_unique_hits(self):
        keyword = [{"id": "keyword"}, {"id": "both"}]
        dense = [{"id": "dense"}, {"id": "both"}]
        self.assertEqual([hit["id"] for hit in fuse(keyword, dense, 3)], ["both", "dense", "keyword"])
        self.assertEqual(fuse(keyword, [], 1), keyword[:1])
