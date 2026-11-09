import argparse
import json
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb

from corpus.catalog import connect
from corpus.dependent_policy_review import evaluate_amendment
from corpus.lineage_catalog import SOURCES, read_reviewed_revision
from corpus.publication import PUBLICATION_LOCK


ProcessingStatus = Literal[
    "invalid", "duplicate", "stale", "review_required", "no_findings", "evidence_gap", "dependency_error",
]


def process_publication(connection, publication_id: UUID) -> ProcessingStatus:
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (PUBLICATION_LOCK,))
        publication = connection.execute(
            """SELECT p.edition_id, p.source_sha256 FROM edition_publication p
               JOIN publication_outbox o ON o.publication_id = p.id WHERE p.id = %s""",
            (publication_id,),
        ).fetchone()
        if publication is None:
            return "invalid"
        if connection.execute(
            "SELECT 1 FROM publication_receipt WHERE publication_id = %s", (publication_id,),
        ).fetchone():
            return "duplicate"

        edition_id = publication["edition_id"]
        source = SOURCES.get(edition_id)
        if source is None or source["sha256"] != publication["source_sha256"]:
            return "evidence_gap"
        targets = {item["provision"]: item["previous_year"] for item in source["revisions"] if "previous_year" in item}
        if not targets:
            return _record_receipt(connection, publication_id, "no_findings")
        active = _active_targets(connection, targets, source["first_year"])
        if not active:
            return _record_receipt(connection, publication_id, "stale")
        if _flag_unresolved_references(connection, publication_id, edition_id, active):
            return "evidence_gap"

        report = evaluate_amendment(edition_id, verify_projection=False)
        if report.status in ("evidence_gap", "dependency_error"):
            return report.status
        findings = [item for item in report.findings if item.comparison.right.scope.provision_id in active]
        owners = connection.execute(
            "SELECT policy_id, owner FROM policy_review_owner WHERE policy_id = ANY(%s)",
            ([item.policy_id for item in findings],),
        ).fetchall()
        by_policy = {row["policy_id"]: row["owner"] for row in owners}
        if any(item.policy_id not in by_policy for item in findings):
            return "evidence_gap"
        for item in findings:
            _open_case(
                connection, publication_id, item.revision_id, item.policy_id, report.rule_version,
                by_policy[item.policy_id], item.model_dump(mode="json"),
            )
        return _record_receipt(connection, publication_id, "review_required" if findings else "no_findings")


def _active_targets(connection, targets: dict[str, int], year: int) -> dict[str, int]:
    superseded = set()
    for row in connection.execute("SELECT edition_id, source_sha256 FROM edition_publication").fetchall():
        source = SOURCES.get(row["edition_id"])
        if source and source["sha256"] == row["source_sha256"] and source["first_year"] > year:
            superseded.update(item["provision"] for item in source["revisions"] if "previous_year" in item)
    return {provision: prior for provision, prior in targets.items() if provision not in superseded}


def _flag_unresolved_references(connection, publication_id: UUID, edition_id: str, targets: dict[str, int]) -> bool:
    expected = {provision: f"{provision}@{year}" for provision, year in targets.items()}
    rows = connection.execute(
        "SELECT id, provision_id FROM lineage_revision WHERE id = ANY(%s)", (list(expected.values()),),
    ).fetchall()
    actual = {row["provision_id"]: row["id"] for row in rows}
    unresolved = False
    for provision, predecessor in expected.items():
        if actual.get(provision) == predecessor:
            continue
        revision_id, *_, span = read_reviewed_revision(edition_id, provision)
        source_path = f"/lineage/sources/{edition_id}/{SOURCES[edition_id]['sha256']}"
        if span.obj["page"] is not None:
            source_path += f"#page={span.obj['page']}"
        _open_case(
            connection, publication_id, revision_id, predecessor, "unresolved-amendment@1", "catalog-review",
            {"expected_predecessor_id": predecessor, "amendment": span.obj, "source_path": source_path},
        )
        unresolved = True
    return unresolved


def _open_case(connection, publication_id, revision_id, subject_id, rule_version, owner, evidence):
    connection.execute(
        """INSERT INTO review_case (publication_id, revision_id, subject_id, rule_version, owner, evidence)
           VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (revision_id, subject_id, rule_version) DO NOTHING""",
        (publication_id, revision_id, subject_id, rule_version, owner, Jsonb(evidence)),
    )


def _record_receipt(connection, publication_id, outcome) -> ProcessingStatus:
    connection.execute(
        "INSERT INTO publication_receipt (publication_id, outcome) VALUES (%s, %s)", (publication_id, outcome),
    )
    return outcome


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Open the review cases for a local publication.")
    parser.add_argument("publication_id", type=UUID)
    args = parser.parse_args()
    with connect(connect_timeout=3, options="-c statement_timeout=10000") as connection:
        rows = connection.execute(
            "SELECT * FROM review_case WHERE publication_id = %s ORDER BY id", (args.publication_id,),
        ).fetchall()
    print(json.dumps(rows, indent=2, default=str))
