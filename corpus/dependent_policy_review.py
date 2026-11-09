import argparse
import json
from typing import Literal

from psycopg import OperationalError
from psycopg.errors import QueryCanceled, UndefinedTable
from pydantic import Field

from corpus.catalog import connect
from corpus.compare_provisions import ProvisionComparison, compare_provisions
from corpus.investigation_tools import ProvisionLookup, PublicLookup
from corpus.lineage_catalog import SOURCES
from corpus.lineage_impact import amendment_impact


RULE_VERSION = "dependent-policy@1"


class ReviewFinding(PublicLookup):
    revision_id: str
    policy_id: str
    policy: str
    dependency_evidence: str
    comparison: ProvisionComparison


class AmendmentReview(PublicLookup):
    edition_id: str
    status: Literal["review_required", "no_findings", "evidence_gap", "dependency_error"]
    rule_version: str = RULE_VERSION
    findings: list[ReviewFinding] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


def evaluate_amendment(edition_id: str, *, verify_projection: bool = True) -> AmendmentReview:
    if edition_id not in SOURCES:
        raise ValueError("Unknown reviewed public edition.")
    try:
        with connect(connect_timeout=3, options="-c statement_timeout=3000") as connection:
            impact = amendment_impact(connection, edition_id, verify_projection=verify_projection)
    except (OperationalError, QueryCanceled, UndefinedTable):
        return AmendmentReview(
            edition_id=edition_id, status="dependency_error", gaps=["The reviewed impact catalog is unavailable."],
        )
    if impact["status"] != "supported":
        return AmendmentReview(edition_id=edition_id, status="evidence_gap", gaps=impact["gaps"])

    year = SOURCES[edition_id]["first_year"]
    findings = []
    for change in impact["changes"]:
        if not change["dependents"]:
            continue
        provision_id = change["provision_id"]
        comparison = compare_provisions(
            ProvisionLookup(provision_id=provision_id, academic_year=year - 1),
            ProvisionLookup(provision_id=provision_id, academic_year=year),
            verify_projection=verify_projection,
        )
        if comparison.disposition in ("dependency_error", "evidence_gap"):
            gaps = [
                gap for side in (comparison.left, comparison.right) if side.evidence.status != "supported"
                for gap in (side.evidence.gaps or [side.evidence.detail])
            ]
            return AmendmentReview(edition_id=edition_id, status=comparison.disposition, gaps=gaps)
        if not _matches_change(comparison, change):
            return AmendmentReview(
                edition_id=edition_id, status="evidence_gap",
                gaps=[f"The verified wording does not match the impact revisions for {provision_id}."],
            )
        findings.extend(
            ReviewFinding(
                revision_id=change["revision_id"], policy_id=policy["policy_id"], policy=policy["policy"],
                dependency_evidence=policy["evidence"], comparison=comparison,
            )
            for policy in change["dependents"]
        )
    return AmendmentReview(
        edition_id=edition_id, status="review_required" if findings else "no_findings", findings=findings,
    )


def _matches_change(comparison: ProvisionComparison, change: dict) -> bool:
    prior, current = comparison.left.evidence.citation, comparison.right.evidence.citation
    return (
        comparison.disposition == "succession"
        and prior is not None and prior.revision_id == change["predecessor_id"]
        and current is not None and current.revision_id == change["revision_id"]
        and comparison.right.evidence.predecessor_id == prior.revision_id
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate the dependent policy review rule for one public edition.")
    parser.add_argument("edition_id", choices=SOURCES)
    args = parser.parse_args()
    print(json.dumps(evaluate_amendment(args.edition_id).model_dump(mode="json"), indent=2))
