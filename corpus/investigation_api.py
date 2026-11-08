import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import BoundedSemaphore

from fastapi import APIRouter
from pydantic import Field

from corpus.investigation import Investigation, investigate
from corpus.investigation_run import DEADLINE_DETAIL, DEADLINE_SECONDS, InvestigationRun
from corpus.investigation_tools import PublicLookup


router = APIRouter()
INVESTIGATION_CONCURRENCY = 2
investigation_slots = BoundedSemaphore(INVESTIGATION_CONCURRENCY)
investigation_workers = ThreadPoolExecutor(max_workers=INVESTIGATION_CONCURRENCY, thread_name_prefix="investigation")


class InvestigationQuestion(PublicLookup):
    question: str = Field(min_length=1, max_length=240, pattern=r"\S")


@router.post("/investigate")
async def investigate_policy(request: InvestigationQuestion) -> Investigation:
    if not investigation_slots.acquire(blocking=False):
        return Investigation(status="dependency_error", detail="The investigation service is busy. Try again shortly.")
    run = InvestigationRun(DEADLINE_SECONDS)
    try:
        worker = investigation_workers.submit(copy_context().run, investigate, request.question, run)
    except RuntimeError:
        investigation_slots.release()
        return Investigation(status="dependency_error", detail="The investigation workers are unavailable.")
    # A timed-out request still owns its slot until its worker stops.
    worker.add_done_callback(lambda _worker: investigation_slots.release())
    try:
        return await asyncio.wait_for(asyncio.wrap_future(worker), timeout=run.remaining)
    except TimeoutError:
        return Investigation(status="dependency_error", detail=DEADLINE_DETAIL)
