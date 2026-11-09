import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from corpus.publication_worker import consume_one


class PublicationWorkerTest(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.consumer = MagicMock()
        self.consumer.commit.return_value = [SimpleNamespace(error=None)]
        self.message = self.consumer.poll.return_value
        self.publication_id = uuid4()
        self.message.key.return_value = str(self.publication_id).encode()
        self.message.value.return_value = json.dumps({"publication_id": str(self.publication_id)}).encode()
        self.message.error.return_value = None

    @patch("corpus.publication_worker.process_publication")
    def test_commits_offset_after_processing(self, process):
        def handle(connection, publication_id):
            self.assertIs(connection, self.connection)
            self.assertEqual(publication_id, self.publication_id)
            self.consumer.commit.assert_not_called()
            return "review_required"

        process.side_effect = handle
        self.assertTrue(consume_one(self.connection, self.consumer))
        self.consumer.commit.assert_called_once_with(message=self.message, asynchronous=False)

    @patch("corpus.publication_worker.process_publication", return_value="evidence_gap")
    def test_missing_evidence_leaves_the_offset_uncommitted(self, process):
        with self.assertRaisesRegex(RuntimeError, "evidence_gap"):
            consume_one(self.connection, self.consumer)
        process.assert_called_once_with(self.connection, self.publication_id)
        self.consumer.commit.assert_not_called()

    @patch("corpus.publication_worker.process_publication")
    def test_mismatched_event_key_never_reaches_the_catalog(self, process):
        self.message.key.return_value = str(uuid4()).encode()
        self.assertTrue(consume_one(self.connection, self.consumer))
        process.assert_not_called()
        self.consumer.commit.assert_called_once()
