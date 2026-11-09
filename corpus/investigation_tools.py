from typing import Literal

from pypdfium2 import PdfiumError
from psycopg.errors import UndefinedTable
from pydantic import BaseModel, ConfigDict, Field, field_validator

from corpus.catalog import connect
from corpus.import_source import EDITION_ID
from corpus.lineage import clause_history
from corpus.lineage_catalog import PROVISIONS, SOURCES, read_reviewed_revision, read_reviewed_source
from corpus.review import NUMBER_PATTERN
from corpus.search import PUBLIC_CHECKSUM, lookup_identifier, page_url


class PublicLookup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ProvisionLookup(PublicLookup):
    provision_id: str = Field(max_length=80)
    academic_year: int = Field(ge=2020, le=2100)

    @field_validator("provision_id")
    @classmethod
    def public_provision(cls, value: str) -> str:
        if value not in PROVISIONS:
            raise ValueError("Unknown public provision.")
        return value


class IdentifierLookup(PublicLookup):
    number: str = Field(max_length=40, pattern=f"^(?i:{NUMBER_PATTERN})$")


class InvestigationCitation(PublicLookup):
    id: str
    quote: str
    locator: str
    source_path: str
    page: int | None = None
    revision_id: str | None = None
    first_year: int | None = None
    end_year: int | None = None


class ToolResult(PublicLookup):
    status: Literal["supported", "evidence_gap", "dependency_error"]
    detail: str
    citation: InvestigationCitation | None = None
    predecessor_id: str | None = None
    gaps: list[str] = Field(default_factory=list)


def resolve_provision(request: ProvisionLookup, *, verify_projection: bool = True) -> ToolResult:
    try:
        with connect(connect_timeout=3, options="-c statement_timeout=3000") as connection:
            history = clause_history(
                connection, request.provision_id, request.academic_year, verify_projection=verify_projection,
            )
    except UndefinedTable as error:
        raise OSError("The reviewed lineage catalog is unavailable.") from error

    revision = history["applicable"]
    if history["status"] != "supported" or not revision:
        return ToolResult(
            status="evidence_gap", detail="Applicable wording could not be verified.", gaps=history["gaps"],
        )

    citation = _verified_citation(revision, request)
    if citation is None:
        return ToolResult(
            status="evidence_gap", detail="The catalog wording could not be matched to the pinned source.",
        )
    predecessor = revision["predecessor_id"]
    if predecessor and not any(
        link == {"type": "AMENDS", "from": revision["id"], "to": predecessor, "evidence_id": citation.id}
        for link in history["amendments"]
    ):
        return ToolResult(status="evidence_gap", detail="The reviewed predecessor link could not be verified.")
    return ToolResult(
        status="supported", detail=f"Reviewed wording for {PROVISIONS[request.provision_id]}.",
        citation=citation, predecessor_id=predecessor,
    )


def resolve_identifier(request: IdentifierLookup) -> ToolResult:
    try:
        with connect(connect_timeout=3, options="-c statement_timeout=3000") as connection:
            result = lookup_identifier(connection, request.number)
    except UndefinedTable as error:
        raise OSError("The public identifier catalog is unavailable.") from error
    if (
        not result or not result["evidence"]
        or result["edition_id"] != EDITION_ID or result["sha256"] != PUBLIC_CHECKSUM
    ):
        return ToolResult(status="evidence_gap", detail="No verified public evidence matched that notification number.")
    evidence = result["evidence"]
    checksum, edition = result["sha256"], result["edition_id"]
    try:
        read_reviewed_source(edition)
    except (KeyError, OSError, ValueError):
        return ToolResult(status="evidence_gap", detail="The pinned notification source could not be verified.")
    return ToolResult(
        status="supported", detail=f"{result['issuer']} notification dated {result['notification_date']}.",
        citation=InvestigationCitation(
            id=f"{checksum}:{evidence.page}:{evidence.start}:{evidence.end}",
            quote=evidence.value, locator=f"Notification number, PDF page {evidence.page}",
            source_path=page_url(evidence.page), page=evidence.page,
        ),
    )


def _verified_citation(revision: dict, request: ProvisionLookup) -> InvestigationCitation | None:
    edition = revision["edition_id"]
    try:
        expected = read_reviewed_revision(edition, request.provision_id)
    except (KeyError, StopIteration, OSError, ValueError, PdfiumError):
        return None
    keys = ("id", "provision_id", "edition_id", "first_year", "end_year", "predecessor_id")
    evidence = revision["evidence"]
    checksum = SOURCES[edition]["sha256"]
    if (
        tuple(revision[key] for key in keys) != expected[:-1]
        or evidence != expected[-1].obj
        or revision["source"]["sha256"] != checksum
        or request.academic_year < revision["first_year"]
        or revision["end_year"] is not None and request.academic_year >= revision["end_year"]
    ):
        return None
    path = f"/lineage/sources/{edition}/{checksum}"
    if evidence["page"] is not None:
        path += f"#page={evidence['page']}"
    return InvestigationCitation(
        id=evidence["id"], quote=evidence["quote"], locator=evidence["locator"],
        source_path=path, page=evidence["page"], revision_id=revision["id"], first_year=revision["first_year"],
        end_year=revision["end_year"],
    )
