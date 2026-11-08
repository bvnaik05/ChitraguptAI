from hashlib import sha256
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response
from psycopg.errors import UndefinedTable

from corpus.catalog import connect
from corpus.import_source import MAX_BYTES
from corpus.lineage import clause_history, reviewed_sources
from corpus.lineage_catalog import PROVISIONS, SOURCES, source_path
from corpus.lineage_impact import amendment_impact


router = APIRouter(prefix="/lineage")
PublicId = Annotated[str, Path(min_length=1, max_length=80)]
AcademicYear = Annotated[int, Query(ge=2020, le=2100)]
Checksum = Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")]


@router.get("/provisions")
def provisions():
    return [{"id": key, "label": label} for key, label in PROVISIONS.items()]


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
            if edition_id not in reviewed_sources(connection):
                raise HTTPException(404, "Reviewed source not found.")
    except UndefinedTable as error:
        raise HTTPException(404, "Reviewed source not found.") from error

    try:
        with source_path(edition_id).open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except OSError as error:
        raise HTTPException(404, "Reviewed source not found.") from error
    if len(data) > MAX_BYTES or sha256(data).hexdigest() != checksum:
        raise HTTPException(422, "The source failed checksum verification.")

    pdf = SOURCES[edition_id]["format"] == "pdf"
    return Response(
        data,
        media_type="application/pdf" if pdf else "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{edition_id}.pdf"' if pdf
                 else f'attachment; filename="{edition_id}.html"',
                 "X-Content-Type-Options": "nosniff"},
    )


@router.get("/editions/{edition_id}/impact")
def impact(edition_id: PublicId):
    if edition_id not in SOURCES:
        raise HTTPException(404, "Public edition not found.")
    try:
        with connect() as connection:
            return amendment_impact(connection, edition_id)
    except UndefinedTable as error:
        raise HTTPException(503, "The reviewed lineage catalog has not been initialized.") from error
