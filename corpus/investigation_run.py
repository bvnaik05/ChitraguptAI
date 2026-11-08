from time import monotonic
from typing import Callable, TypeVar

from psycopg import OperationalError
from psycopg.errors import QueryCanceled

from corpus.investigation_tools import ToolResult


DEADLINE_SECONDS = 20
MAX_TOOL_CALLS = 6
DEADLINE_DETAIL = "The investigation reached its deadline."
Input = TypeVar("Input")


class InvestigationRun:
    def __init__(self, timeout: float = DEADLINE_SECONDS):
        self.deadline = monotonic() + timeout
        self.calls = 0

    @property
    def remaining(self) -> float:
        return max(0, self.deadline - monotonic())

    def call(self, tool: Callable[[Input], ToolResult], request: Input) -> ToolResult:
        if self.remaining <= 0:
            return ToolResult(status="dependency_error", detail=DEADLINE_DETAIL)
        if self.calls >= MAX_TOOL_CALLS:
            return ToolResult(status="dependency_error", detail="The investigation reached its tool-call limit.")
        self.calls += 1
        try:
            result = tool(request)
        except (OSError, OperationalError, QueryCanceled):
            result = ToolResult(status="dependency_error", detail="A public evidence dependency is unavailable.")
        if self.remaining <= 0:
            return ToolResult(status="dependency_error", detail=DEADLINE_DETAIL)
        return result
