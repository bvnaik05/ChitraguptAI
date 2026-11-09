from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path
from psycopg.errors import UndefinedTable
from pydantic import BaseModel

from corpus.catalog import connect
from corpus.lineage import reviewed_sources
from corpus.lineage_catalog import SOURCES


router = APIRouter(prefix="/documents")
DocumentId = Annotated[str, Path(min_length=1, max_length=80)]


class ReviewedSource(BaseModel):
    edition_id: str
    instrument_id: str
    kind: Literal["principal", "amendment"]
    issuer: str
    notification_number: str
    notification_date: date
    gazette_date: date | None
    sha256: str
    locator: str
    source_url: str
    snapshot_url: str
    retrieved_at: datetime


class DocumentMetadata(ReviewedSource):
    first_academic_year: int
    source_format: Literal["pdf", "html"]
    review_status: Literal["reviewed"] = "reviewed"


@router.get("")
def documents() -> list[DocumentMetadata]:
    return _metadata_for(list(SOURCES))


@router.get("/{edition_id}")
def document_metadata(edition_id: DocumentId) -> DocumentMetadata:
    if edition_id not in SOURCES:
        raise HTTPException(404, "Public document not found.")
    sources = _metadata_for([edition_id])
    if not sources:
        raise HTTPException(404, "Public document not found.")
    return sources[0]


def _metadata_for(editions):
    try:
        with connect(connect_timeout=3, options="-c statement_timeout=3000") as connection:
            sources = reviewed_sources(connection, editions=editions)
    except UndefinedTable as error:
        raise HTTPException(503, "The reviewed catalog has not been initialized.") from error
    return [
        DocumentMetadata(**source, first_academic_year=SOURCES[edition]["first_year"],
                         source_format=SOURCES[edition]["format"])
        for edition, source in sources.items()
    ]
