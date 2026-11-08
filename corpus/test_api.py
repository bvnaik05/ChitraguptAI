import unittest
from threading import Event, Lock
from unittest.mock import patch

import anyio

from corpus.answer import Answer
from corpus.api import ANSWER_CONCURRENCY, Question, answer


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
