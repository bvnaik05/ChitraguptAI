import json
import unittest
from unittest.mock import MagicMock
from uuid import uuid4

from confluent_kafka import KafkaError, KafkaException

from corpus.publication_relay import relay_one


class PublicationRelayTest(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.producer = MagicMock()
        self.publication_id = uuid4()
        self.connection.execute.return_value.fetchone.return_value = {"publication_id": self.publication_id}
        self.producer.flush.return_value = 0

    def test_confirmed_event_is_marked_sent(self):
        def deliver(topic, key, value, on_delivery):
            self.assertEqual(topic, "publication")
            self.assertEqual(key, str(self.publication_id))
            self.assertEqual(json.loads(value), {"publication_id": key})
            on_delivery(None, None)

        self.producer.produce.side_effect = deliver
        self.assertTrue(relay_one(self.connection, self.producer, "publication"))
        self.assertEqual(self.connection.execute.call_count, 2)
        self.assertIn("SET sent_at", self.connection.execute.call_args.args[0])

    def test_timeout_or_delivery_error_keeps_event_pending(self):
        for error in (None, KafkaError(KafkaError._MSG_TIMED_OUT)):
            with self.subTest(error=error):
                self.connection.execute.reset_mock()
                if error:
                    self.producer.produce.side_effect = lambda *_, on_delivery, **__: on_delivery(error, None)
                with self.assertRaises(KafkaException if error else TimeoutError):
                    relay_one(self.connection, self.producer, "publication")
                self.assertEqual(self.connection.execute.call_count, 1)
