import argparse
from typing import Literal

from psycopg import OperationalError
from psycopg.errors import QueryCanceled
from pydantic import ValidationError

from corpus.investigation_tools import ProvisionLookup, PublicLookup, ToolResult, resolve_provision
from corpus.lineage_catalog import PROVISIONS


class ComparisonSide(PublicLookup):
    scope: ProvisionLookup
    evidence: ToolResult


class ComparisonRequest(PublicLookup):
    left: ProvisionLookup
    right: ProvisionLookup


class ProvisionComparison(PublicLookup):
    disposition: Literal["same_revision", "succession", "different_provisions", "evidence_gap", "dependency_error"]
    left: ComparisonSide
    right: ComparisonSide


def compare_provisions(
    left: ProvisionLookup, right: ProvisionLookup, *, verify_projection: bool = True,
) -> ProvisionComparison:
    first = _read_evidence(left, verify_projection)
    second = first if left == right else _read_evidence(right, verify_projection)

    if "dependency_error" in (first.status, second.status):
        disposition = "dependency_error"
    elif first.status != "supported" or second.status != "supported":
        disposition = "evidence_gap"
    elif left.provision_id != right.provision_id:
        disposition = "different_provisions"
    elif first.citation.revision_id == second.citation.revision_id:
        disposition = "same_revision"
    else:
        # The lookup verifies the amendment chain up to each selected revision.
        disposition = "succession"

    return ProvisionComparison(
        disposition=disposition,
        left=ComparisonSide(scope=left, evidence=first),
        right=ComparisonSide(scope=right, evidence=second),
    )


def _read_evidence(scope: ProvisionLookup, verify_projection: bool) -> ToolResult:
    try:
        result = resolve_provision(scope, verify_projection=verify_projection)
    except (OSError, OperationalError, QueryCanceled):
        return ToolResult(status="dependency_error", detail="A public evidence dependency is unavailable.")
    if result.status == "supported" and (result.citation is None or result.citation.revision_id is None):
        return ToolResult(status="evidence_gap", detail="The lookup returned no verified revision citation.")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare two reviewed public provisions by academic year.")
    parser.add_argument("left_provision", choices=PROVISIONS)
    parser.add_argument("left_year", type=int)
    parser.add_argument("right_provision", choices=PROVISIONS)
    parser.add_argument("right_year", type=int)
    args = parser.parse_args()
    try:
        left = ProvisionLookup(provision_id=args.left_provision, academic_year=args.left_year)
        right = ProvisionLookup(provision_id=args.right_provision, academic_year=args.right_year)
    except ValidationError as error:
        parser.error(error.errors()[0]["msg"])
    print(compare_provisions(left, right).model_dump_json(indent=2))
