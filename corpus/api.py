from contextlib import closing
from io import BytesIO
from typing import Annotated, Literal

import pypdfium2 as pdfium
from anyio import CapacityLimiter, Semaphore, WouldBlock, to_thread
from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.responses import JSONResponse, Response
from psycopg import OperationalError
from pydantic import BaseModel, ConfigDict, Field

from corpus.answer import Answer, answer_question
from corpus.catalog import connect
from corpus.documents_api import router as documents_router
from corpus.extract import MAX_PAGES, NativeEvidenceUnavailable, pdf_lock, read_source_pdf
from corpus.import_source import EDITION_ID
from corpus.investigation_api import router as investigation_router
from corpus.lineage_api import router as lineage_router
from corpus.pilot_health import router as health_router
from corpus.pilot_tracing import lifespan, trace_request
from corpus.ranked_search import ranked_search
from corpus.review import notification_evidence
from corpus.search import PUBLIC_CHECKSUM, lookup_identifier
from corpus.workspace_api import router as workspace_router


app = FastAPI(title="ChitraguptAI intake", lifespan=lifespan)
app.middleware("http")(trace_request)
app.include_router(health_router)
app.include_router(lineage_router)
app.include_router(investigation_router)
app.include_router(documents_router)
app.include_router(workspace_router)
Checksum = Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")]
SearchQuery = Annotated[str, Query(min_length=1, max_length=240, pattern=r"\S")]
ANSWER_CONCURRENCY = 2
answer_slots = Semaphore(ANSWER_CONCURRENCY)
answer_workers = CapacityLimiter(ANSWER_CONCURRENCY)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=240, pattern=r"\S")
    edition_id: str = Field(default=EDITION_ID, min_length=1, max_length=100)
    academic_year: int | None = Field(default=None, ge=2020, le=2100, strict=True)


@app.exception_handler(OperationalError)
def catalog_unavailable(_request, _error):
    return JSONResponse({"detail": "The catalog is unavailable."}, status_code=503)


@app.post("/answer")
async def answer(request: Question) -> Answer:
    try:
        answer_slots.acquire_nowait()
    except WouldBlock:
        return Answer(status="dependency_error", detail="The answer service is busy. Try again shortly.")
    try:
        return await to_thread.run_sync(
            answer_question, request.question, request.edition_id, request.academic_year, limiter=answer_workers
        )
    finally:
        answer_slots.release()


@app.get("/search/identifier")
def find_identifier(q: SearchQuery):
    try:
        with connect() as connection:
            return lookup_identifier(connection, q)
    except NativeEvidenceUnavailable as error:
        raise HTTPException(503, "The notification evidence is unavailable.") from error


@app.get("/search")
def search(
    q: SearchQuery, limit: Annotated[int, Query(ge=1, le=20)] = 5,
    stage: Literal["bm25", "dense", "hybrid", "reranked"] = "bm25",
):
    try:
        return ranked_search(q, limit, stage)
    except OSError as error:
        raise HTTPException(503, "Public search is unavailable.") from error


@app.get("/artifacts")
def list_artifacts():
    with connect() as connection:
        return connection.execute(
            """SELECT a.edition_id, a.sha256, a.source_url, a.retrieved_at, e.notification_date, i.issuer
               FROM source_artifact a
               JOIN edition e ON a.edition_id = e.id
               JOIN instrument i ON e.instrument_id = i.id
               WHERE a.edition_id = %s AND a.sha256 = %s
               ORDER BY a.retrieved_at DESC, a.sha256""",
            (EDITION_ID, PUBLIC_CHECKSUM),
        ).fetchall()


@app.get("/artifacts/{checksum}/extractions")
def list_extractions(checksum: Checksum):
    _require_public_artifact(checksum)
    with connect() as connection:
        runs = connection.execute(
            """SELECT e.id, e.edition_id, e.sha256, e.method, e.parser_version, e.status, e.created_at,
                      e.snapshot_sha256, e.page_count, r.decision, r.decided_at, r.evidence AS saved_evidence
               FROM extraction e LEFT JOIN review_decision r ON r.extraction_id = e.id
               WHERE e.edition_id = %s AND e.sha256 = %s
               ORDER BY e.created_at DESC, e.id""",
            (EDITION_ID, checksum),
        ).fetchall()
    for run in runs:
        saved = run.pop("saved_evidence")
        run["evidence"] = None
        if run["decision"] == "rejected":
            continue
        try:
            evidence = notification_evidence(run)
            if evidence and (run["decision"] != "accepted" or evidence.model_dump() == saved):
                run["evidence"] = evidence
        except NativeEvidenceUnavailable:
            run["evidence_error"] = "The extraction evidence is unavailable."
    return runs


@app.get("/artifacts/{checksum}/page")
def render_page(checksum: Checksum, page: Annotated[int, Query(ge=1, le=MAX_PAGES)]):
    _require_public_artifact(checksum)
    with connect() as connection:
        source = connection.execute(
            "SELECT 1 FROM source_artifact WHERE edition_id = %s AND sha256 = %s",
            (EDITION_ID, checksum),
        ).fetchone()
    if source is None:
        raise HTTPException(404, "Artifact not found.")

    try:
        data = read_source_pdf(checksum)
        with pdf_lock, pdfium.PdfDocument(data) as document:
            if page > len(document):
                raise HTTPException(404, "Page not found.")
            with closing(document[page - 1]) as pdf_page:
                scale = min(2, 1500 / max(pdf_page.get_size()))
                with closing(pdf_page.render(scale=scale)) as bitmap:
                    output = BytesIO()
                    bitmap.to_pil().save(output, format="PNG")
    except (OSError, ValueError, pdfium.PdfiumError):
        raise HTTPException(422, "The source PDF could not be rendered.") from None
    return Response(output.getvalue(), media_type="image/png")


def _require_public_artifact(checksum):
    if checksum != PUBLIC_CHECKSUM:
        raise HTTPException(404, "Artifact not found.")
