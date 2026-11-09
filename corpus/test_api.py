import unittest
from threading import Event, Lock
from unittest.mock import patch

import anyio
from fastapi.testclient import TestClient

from corpus.answer import Answer
from corpus.api import ANSWER_CONCURRENCY, Question, answer, app
from corpus.search import PUBLIC_CHECKSUM


class PublicArtifactTest(unittest.TestCase):
    def test_unreviewed_versions_cannot_open_pages_or_extraction_runs(self):
        client = TestClient(app)
        with patch("corpus.api.connect") as connect:
            for suffix in ("page?page=1", "extractions"):
                response = client.get(f"/artifacts/{'a' * 64}/{suffix}")
                self.assertEqual(response.status_code, 404)
            connect.assert_not_called()

    def test_saved_review_evidence_cannot_bypass_verification(self):
        client = TestClient(app)
        with patch("corpus.api.connect") as connect, patch("corpus.api.notification_evidence", return_value=None):
            cursor = connect.return_value.__enter__.return_value.execute.return_value
            cursor.fetchall.return_value = [{"decision": "accepted", "saved_evidence": {"quote": "private draft"}}]
            response = client.get(f"/artifacts/{PUBLIC_CHECKSUM}/extractions")
        self.assertEqual(response.json(), [{"decision": "accepted", "evidence": None}])


class AnswerAdmissionTest(unittest.TestCase):
    def test_blocked_answers_leave_default_workers_available(self):
        async def exercise():
            all_started, release = Event(), Event()
            counter_lock = Lock()
            running = 0
            question = Question(question="Academic audit?")
            default_workers = anyio.to_thread.current_default_thread_limiter()
            original_limit = default_workers.total_tokens

            def blocked(*_args):
                nonlocal running
                with counter_lock:
                    running += 1
                    if running == ANSWER_CONCURRENCY:
                        all_started.set()
                release.wait(20)
                return Answer(status="evidence_gap", detail="Test answer")

            default_workers.total_tokens = 1
            try:
                with patch("corpus.api.answer_question", side_effect=blocked):
                    async with anyio.create_task_group() as tasks:
                        try:
                            for _ in range(ANSWER_CONCURRENCY):
                                tasks.start_soon(answer, question)
                            with anyio.fail_after(10):
                                while not all_started.is_set():
                                    await anyio.sleep(0.01)
                                busy = await answer(question)
                                self.assertIn("busy", busy.detail)
                                self.assertEqual(await anyio.to_thread.run_sync(lambda: "available"), "available")
                        finally:
                            release.set()
            finally:
                default_workers.total_tokens = original_limit

        anyio.run(exercise)
