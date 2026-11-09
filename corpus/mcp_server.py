import os
from typing import Annotated, Literal
from urllib.parse import quote, urlencode

from anyio import to_thread
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError

from corpus.answer import Answer
from corpus.compare_provisions import ComparisonRequest, ProvisionComparison
from corpus.documents_api import DocumentMetadata
from corpus.import_source import EDITION_ID
from corpus.investigation_tools import ProvisionLookup
from corpus.lineage_api import DocumentLineage
from corpus.local_service import LocalServiceHTTPError, request_json


API_PORT = int(os.environ.get("CHITRAGUPT_MCP_API_PORT", "8000"))
server = MCPServer(
    "ChitraguptAI",
    instructions=f"Read reviewed public UGC policy. Resolve source paths against http://127.0.0.1:{API_PORT}.",
)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
Query = Annotated[str, Field(strict=True, min_length=1, max_length=240, pattern=r"\S")]
EditionId = Annotated[str, Field(strict=True, min_length=1, max_length=80, pattern=r"^[a-z0-9-]+$")]
SearchStage = Literal["bm25", "dense", "hybrid", "reranked"]


class SearchPassage(BaseModel):
    id: str
    sha256: str
    page: int
    start: int
    end: int
    text: str
    page_url: str


class DocumentSearch(BaseModel):
    edition_id: Literal[EDITION_ID] = EDITION_ID
    stage: SearchStage
    passages: list[SearchPassage]


class PolicyQuestionResult(BaseModel):
    requested_edition_id: str
    academic_year: int | None
    answer: Answer


@server.tool(annotations=READ_ONLY)
async def search_documents(
    query: Query, limit: Annotated[int, Field(strict=True, ge=1, le=20)] = 5,
    stage: SearchStage = "bm25",
) -> DocumentSearch:
    """Search verified passages in the reviewed public 2020 regulation."""
    params = urlencode({"q": query, "limit": limit, "stage": stage})
    passages = await to_thread.run_sync(_read_public_api, f"/search?{params}")
    return _validated(DocumentSearch, {"stage": stage, "passages": passages})


@server.tool(annotations=READ_ONLY)
async def get_document_metadata(edition_id: EditionId) -> DocumentMetadata:
    """Read the provenance, scope, and pinned source for a reviewed public edition."""
    data = await to_thread.run_sync(_read_public_api, f"/documents/{quote(edition_id, safe='')}")
    return _validated(DocumentMetadata, data)


@server.tool(annotations=READ_ONLY)
async def get_document_lineage(edition_id: EditionId) -> DocumentLineage:
    """Read verified amendment links and known evidence gaps for a public edition."""
    edition = quote(edition_id, safe="")
    data = await to_thread.run_sync(_read_public_api, f"/lineage/editions/{edition}/impact")
    return _validated(DocumentLineage, data)


@server.tool(annotations=READ_ONLY)
async def compare_provisions(left: ProvisionLookup, right: ProvisionLookup) -> ProvisionComparison:
    """Compare two reviewed public provisions at the requested academic years."""
    request = ComparisonRequest(left=left, right=right)
    data = await to_thread.run_sync(_read_public_api, "/lineage/compare", "POST", request.model_dump(), 40)
    return _validated(ProvisionComparison, data)


@server.tool(annotations=READ_ONLY)
async def ask_policy_question(
    question: Query, edition_id: EditionId = EDITION_ID,
    academic_year: Annotated[int, Field(strict=True, ge=2020, le=2100)] | None = None,
) -> PolicyQuestionResult:
    """Ask the browser's public Q&A service for cited 2020 wording or an evidence gap."""
    payload = {"question": question, "edition_id": edition_id, "academic_year": academic_year}
    data = await to_thread.run_sync(_read_public_api, "/answer", "POST", payload)
    return _validated(PolicyQuestionResult, {
        "requested_edition_id": edition_id, "academic_year": academic_year, "answer": data,
    })


def _validated(model, data):
    try:
        return model.model_validate(data)
    except ValidationError:
        raise ToolError("The public policy API returned an invalid result.") from None


def _read_public_api(path, method="GET", body=None, timeout=25):
    try:
        return request_json(API_PORT, path, method, body, timeout=timeout)
    except LocalServiceHTTPError as error:
        if error.status == 404:
            raise ToolError("Public evidence not found.") from None
        raise ToolError("The public policy API could not complete the request.") from None
    except OSError:
        raise ToolError("The public policy API is unavailable.") from None


if __name__ == "__main__":
    server.run(transport="stdio")
