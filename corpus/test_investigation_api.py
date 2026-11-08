import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event
from unittest.mock import patch

from pydantic import ValidationError

from corpus.investigation import Investigation
from corpus.investigation_api import InvestigationQuestion, investigate_policy
from corpus.investigation_run import DEADLINE_DETAIL


class InvestigationApiTest(unittest.TestCase):
    def test_strict_question_body(self):
        for payload in ({"question": " "}, {"question": "a" * 241}, {"question": 17},
                        {"question": "a", "tool": "read_private"}, {"question": "a", "deadline": 500}):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                InvestigationQuestion(**payload)

    def test_http_deadline_keeps_timed_out_worker_slot_until_it_finishes(self):
        release, started = Event(), Event()
        slots = BoundedSemaphore(1)

        def blocked(*_args):
            started.set()
            release.wait(10)
            return Investigation(status="evidence_gap", detail="late worker")

        async def exercise():
            question = InvestigationQuestion(question="A scoped question")
            try:
                first = await investigate_policy(question)
                self.assertTrue(started.is_set())
                self.assertEqual(first.detail, DEADLINE_DETAIL)
                self.assertEqual(first.citations, [])
                second = await investigate_policy(question)
                self.assertIn("busy", second.detail)
                self.assertEqual(await asyncio.to_thread(lambda: "available"), "available")
            finally:
                release.set()

        with ThreadPoolExecutor(max_workers=1) as worker, \
             patch("corpus.investigation_api.investigation_workers", worker), \
             patch("corpus.investigation_api.investigation_slots", slots), \
             patch("corpus.investigation_api.DEADLINE_SECONDS", 0.2), \
             patch("corpus.investigation_api.investigate", side_effect=blocked) as lookup:
            asyncio.run(exercise())
        lookup.assert_called_once()
        self.assertTrue(slots.acquire(blocking=False))
