from typing import Literal, TypedDict

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import Field

from corpus.investigation_intent import ChangeLookup, route_intent
from corpus.investigation_run import InvestigationRun
from corpus.investigation_tools import (
    IdentifierLookup,
    InvestigationCitation,
    ProvisionLookup,
    PublicLookup,
    ToolResult,
    resolve_identifier,
    resolve_provision,
)


class Investigation(PublicLookup):
    status: Literal["supported", "partial", "clarification", "evidence_gap", "dependency_error"]
    detail: str
    academic_year: int | None = None
    citations: list[InvestigationCitation] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class ChangeState(TypedDict, total=False):
    request: ChangeLookup
    run: InvestigationRun
    latest: ToolResult
    result: Investigation


def investigate(question: str, run: InvestigationRun | None = None) -> Investigation:
    run = run if run is not None else InvestigationRun()
    request = route_intent(question)
    if request is None:
        run.intent = "unresolved"
        return Investigation(
            status="clarification",
            detail="Give a notification number, or name one reviewed Regulation 3 provision and its academic year.",
        )
    if isinstance(request, ChangeLookup):
        run.intent = "change"
        # Graph state contains source excerpts. Keep it out of hosted tracing.
        try:
            with tracing_context(enabled=False):
                return change_graph.invoke({"request": request, "run": run}, {"recursion_limit": 4})["result"]
        except GraphRecursionError:
            return Investigation(
                status="dependency_error", detail="The investigation reached its workflow step limit.",
                academic_year=request.academic_year,
            )
    if isinstance(request, IdentifierLookup):
        run.intent = "identifier"
        return _as_investigation(run.call("identifier", resolve_identifier, request))
    run.intent = "provision"
    return _as_investigation(run.call("applicable", resolve_provision, request), request.academic_year)


def _read_applicable(state: ChangeState) -> ChangeState:
    request = state["request"]
    latest = state["run"].call("applicable", resolve_provision, request)
    result = _as_investigation(latest, request.academic_year)
    if result.status == "supported":
        citation = result.citations[0]
        if citation.first_year != request.academic_year:
            result.detail = f"The reviewed wording stayed the same for this session. It dates to {citation.first_year}."
        elif latest.predecessor_id is None:
            result.detail = "This is the earliest wording for the provision in the reviewed corpus."
    return {"latest": latest, "result": result}


def _needs_predecessor(state: ChangeState) -> Literal["follow", "finish"]:
    latest = state["latest"]
    if (
        state["result"].status == "supported"
        and latest.citation and latest.predecessor_id
        and 2020 < state["request"].academic_year == latest.citation.first_year
    ):
        return "follow"
    return "finish"


def _read_predecessor(state: ChangeState) -> ChangeState:
    request, latest = state["request"], state["latest"]
    current = state["result"]
    previous = state["run"].call("predecessor", resolve_provision, ProvisionLookup(
        provision_id=request.provision_id, academic_year=request.academic_year - 1,
    ))
    if (
        previous.status != "supported" or previous.citation is None
        or previous.citation.revision_id != latest.predecessor_id
        or previous.citation.id == current.citations[0].id
    ):
        return {"result": current.model_copy(update={
            "status": "partial",
            "detail": "The applicable wording was verified. The wording it replaced could not be verified.",
            "gaps": (
                previous.gaps or [previous.detail] if previous.status != "supported"
                else ["The previous lookup did not return the cited predecessor."]
            ),
        })}
    return {"result": current.model_copy(update={
        "detail": f"The {request.academic_year} wording replaced the wording from {previous.citation.first_year}.",
        "citations": [*current.citations, previous.citation],
    })}


def _as_investigation(tool: ToolResult, year: int | None = None) -> Investigation:
    citation = tool.citation if tool.status == "supported" else None
    if tool.status == "supported" and citation is None:
        return Investigation(status="evidence_gap", detail="The lookup returned no verified citation.", academic_year=year)
    return Investigation(
        status=tool.status, detail=tool.detail, academic_year=year,
        citations=[citation] if citation else [], gaps=tool.gaps,
    )


builder = StateGraph(ChangeState)
builder.add_node("applicable", _read_applicable)
builder.add_node("predecessor", _read_predecessor)
builder.add_edge(START, "applicable")
builder.add_conditional_edges("applicable", _needs_predecessor, {"follow": "predecessor", "finish": END})
builder.add_edge("predecessor", END)
change_graph = builder.compile()
