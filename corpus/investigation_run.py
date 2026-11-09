from threading import Lock
from time import monotonic
from typing import Callable, Literal, TypeVar
from uuid import uuid4

from opentelemetry.trace import get_tracer
from psycopg import OperationalError
from psycopg.errors import QueryCanceled

from corpus.investigation_tools import PublicLookup, ToolResult


DEADLINE_SECONDS = 20
MAX_TOOL_CALLS = 6
DEADLINE_DETAIL = "The investigation reached its deadline."
Input = TypeVar("Input")
Intent = Literal["identifier", "provision", "change", "unresolved"]
Step = Literal["identifier", "applicable", "predecessor"]
tracer = get_tracer(__name__)


class ToolTrace(PublicLookup):
    step: Step
    outcome: Literal["running", "supported", "evidence_gap", "dependency_error"]
    elapsed_ms: int | None = None


class RunTrace(PublicLookup):
    run_id: str
    intent: Intent | None
    tools: list[ToolTrace]
    elapsed_ms: int


class InvestigationRun:
    def __init__(self, timeout: float = DEADLINE_SECONDS):
        self.started = monotonic()
        self.deadline = self.started + timeout
        self.run_id = str(uuid4())
        self.intent: Intent | None = None
        self._tools: list[ToolTrace] = []
        self._lock = Lock()

    @property
    def remaining(self) -> float:
        return max(0, self.deadline - monotonic())

    def snapshot(self) -> RunTrace:
        with self._lock:
            return RunTrace(
                run_id=self.run_id, intent=self.intent, tools=self._tools.copy(),
                elapsed_ms=round((monotonic() - self.started) * 1000),
            )

    def call(self, step: Step, tool: Callable[[Input], ToolResult], request: Input) -> ToolResult:
        started = monotonic()
        if started >= self.deadline:
            return ToolResult(status="dependency_error", detail=DEADLINE_DETAIL)
        with self._lock:
            index = len(self._tools)
            if index >= MAX_TOOL_CALLS:
                return ToolResult(status="dependency_error", detail="The investigation reached its tool-call limit.")
            self._tools.append(ToolTrace(step=step, outcome="running"))
        with tracer.start_as_current_span(
            "investigation.tool", attributes={"chitragupt.run_id": self.run_id, "chitragupt.step": step},
            record_exception=False, set_status_on_exception=False,
        ) as span:
            try:
                result = tool(request)
            except (OSError, OperationalError, QueryCanceled):
                result = ToolResult(status="dependency_error", detail="A public evidence dependency is unavailable.")
            finished = monotonic()
            if finished >= self.deadline:
                result = ToolResult(status="dependency_error", detail=DEADLINE_DETAIL)
            span.set_attribute("chitragupt.outcome", result.status)
        with self._lock:
            self._tools[index] = ToolTrace(
                step=step, outcome=result.status, elapsed_ms=round((finished - started) * 1000),
            )
        return result
