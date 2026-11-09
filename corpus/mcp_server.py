from typing import Annotated, Literal
from urllib.parse import quote, urlencode

from anyio import to_thread
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError

from corpus.documents_api import DocumentMetadata
from corpus.import_source import EDITION_ID
from corpus.lineage_api import DocumentLineage
from corpus.local_service import LocalServiceHTTPError, request_json


server = MCPServer(
    "ChitraguptAI",
    instructions="Read reviewed public UGC policy. Resolve source paths against http://127.0.0.1:8000.",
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


def _validated(model, data):
    try:
        return model.model_validate(data)
    except ValidationError:
        raise ToolError("The public policy API returned an invalid result.") from None


def _read_public_api(path, method="GET", body=None):
    try:
        return request_json(8000, path, method, body, timeout=25)
    except LocalServiceHTTPError as error:
        if error.status == 404:
            raise ToolError("Public evidence not found.") from None
        raise ToolError("The public policy API could not complete the request.") from None
    except OSError:
        raise ToolError("The public policy API is unavailable.") from None


if __name__ == "__main__":
    server.run(transport="stdio")
