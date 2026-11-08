import unittest
from unittest.mock import Mock, patch

from corpus.review import NotificationEvidence
from corpus.search import lookup_identifier


class IdentifierTest(unittest.TestCase):
    def setUp(self):
        self.connection = Mock()
        self.connection.execute.return_value.fetchone.return_value = {
            "notification_number": "1-1/2020 (DEB-I)"
        }

    @patch("corpus.search.notification_evidence")
    def test_exact_number_links_to_its_evidence(self, evidence):
        evidence.return_value = NotificationEvidence(value="1-1/2020(DEB-I)", page=56, start=0, end=15)
        result = lookup_identifier(self.connection, " 1-1/2020(deb-i) ")
        self.assertTrue(result["page_url"].endswith("?page=56"))

    def test_partial_and_different_numbers_are_not_matches(self):
        for query in ("1-1/2020", "1-10/2020 (DEB-I)", "Find 1-1/2020 (DEB-I)"):
            with self.subTest(query=query):
                self.assertIsNone(lookup_identifier(self.connection, query))
