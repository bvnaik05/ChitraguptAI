from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response
from psycopg.errors import UndefinedTable
from pydantic import BaseModel

from corpus.catalog import connect
from corpus.compare_provisions import ComparisonRequest, ProvisionComparison, compare_provisions
from corpus.documents_api import ReviewedSource
from corpus.lineage import catalog_sources, clause_history
from corpus.lineage_catalog import PROVISIONS, SOURCES, read_reviewed_source
from corpus.lineage_impact import amendment_impact


router = APIRouter(prefix="/lineage")
PublicId = Annotated[str, Path(min_length=1, max_length=80)]
AcademicYear = Annotated[int, Query(ge=2020, le=2100)]
Checksum = Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")]


class AmendmentEvidence(BaseModel):
    id: str
    page: int | None
    start: int
    end: int
    locator: str
    quote: str


class DemoDependency(BaseModel):
    policy_id: str
    policy: str
    provision_id: str
    evidence: str


class AmendmentLink(BaseModel):
    type: Literal["AMENDS"] = "AMENDS"
    provision_id: str
    provision: str
    revision_id: str
    predecessor_id: str
    evidence: AmendmentEvidence
    dependents: list[DemoDependency]


class DocumentLineage(BaseModel):
    status: Literal["supported", "evidence_gap"]
    edition_id: str
    source: ReviewedSource | None
    changes: list[AmendmentLink]
    gaps: list[str]


@router.get("/provisions")
def provisions():
    return [{"id": key, "label": label} for key, label in PROVISIONS.items()]


@router.post("/compare")
def compare(request: ComparisonRequest) -> ProvisionComparison:
    return compare_provisions(request.left, request.right)


@router.get("/provisions/{provision_id}")
def history(provision_id: PublicId, academic_year: AcademicYear | None = None):
    if provision_id not in PROVISIONS:
        raise HTTPException(404, "Public provision not found.")
    try:
        with connect() as connection:
            return clause_history(connection, provision_id, academic_year)
    except UndefinedTable as error:
        raise HTTPException(503, "The reviewed lineage catalog has not been initialized.") from error


@router.get("/sources/{edition_id}/{checksum}")
def source_snapshot(edition_id: PublicId, checksum: Checksum):
    if edition_id not in SOURCES or checksum != SOURCES[edition_id]["sha256"]:
        raise HTTPException(404, "Reviewed source not found.")
    try:
        with connect() as connection:
            if not catalog_sources(connection, [edition_id]):
                raise HTTPException(404, "Reviewed source not found.")
    except UndefinedTable as error:
        raise HTTPException(404, "Reviewed source not found.") from error

    try:
        data = read_reviewed_source(edition_id)
    except OSError as error:
        raise HTTPException(404, "Reviewed source not found.") from error
    except ValueError as error:
        raise HTTPException(422, "The source failed checksum verification.") from error

    pdf = SOURCES[edition_id]["format"] == "pdf"
    return Response(
        data,
        media_type="application/pdf" if pdf else "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{edition_id}.pdf"' if pdf
                 else f'attachment; filename="{edition_id}.html"',
                 "X-Content-Type-Options": "nosniff"},
    )


@router.get("/editions/{edition_id}/impact", response_model=DocumentLineage)
def impact(edition_id: PublicId):
    if edition_id not in SOURCES:
        raise HTTPException(404, "Public edition not found.")
    try:
        with connect() as connection:
            return amendment_impact(connection, edition_id)
    except UndefinedTable as error:
        raise HTTPException(503, "The reviewed lineage catalog has not been initialized.") from error
