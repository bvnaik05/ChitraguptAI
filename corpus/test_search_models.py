import unittest
from unittest.mock import patch

from corpus.model_runtime import EMBEDDING_MODEL
from corpus.search_models import EMBEDDING_DIMENSION, embed


class SearchModelTest(unittest.TestCase):
    @patch("corpus.search_models.request_json")
    def test_vectors_follow_input_order(self, request):
        first = [1.0] * EMBEDDING_DIMENSION
        second = [2.0] * EMBEDDING_DIMENSION
        request.return_value = {"model": EMBEDDING_MODEL, "data": [
            {"index": 1, "embedding": second}, {"index": 0, "embedding": first},
        ]}
        self.assertEqual(embed(["first", "second"]), [first, second])
        request.return_value["data"][0]["embedding"] = [0.0] * EMBEDDING_DIMENSION
        with self.assertRaises(OSError):
            embed(["first", "second"])
