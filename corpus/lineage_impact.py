from neo4j.exceptions import DriverError, Neo4jError

from corpus.lineage import expected_editions, reviewed_sources
from corpus.lineage_catalog import PROVISIONS, SOURCES, matches_reviewed_revision
from corpus.lineage_graph import connect_graph, graph_impact


def amendment_impact(connection, edition_id, *, verify_projection=True):
    edition = SOURCES[edition_id]
    year = edition["first_year"]
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        sources = reviewed_sources(connection, year)
        revisions = connection.execute(
            """SELECT r.*, p.edition_id AS prior_edition
               FROM lineage_revision r LEFT JOIN lineage_revision p
                 ON p.id = r.predecessor_id AND p.provision_id = r.provision_id
               WHERE r.edition_id = %s AND r.predecessor_id IS NOT NULL ORDER BY r.id""",
            (edition_id,),
        ).fetchall()
        dependencies = connection.execute(
            """SELECT * FROM lineage_demo_dependency WHERE provision_id = ANY(%s)
               ORDER BY policy_id""",
            ([row["provision_id"] for row in revisions],),
        ).fetchall()

    missing = [key for key in expected_editions(year) if key not in sources]
    gaps = [f"Reviewed source unavailable: {key}." for key in missing]
    expected_targets = {row["provision"] for row in edition["revisions"] if "previous_year" in row}
    if {row["provision_id"] for row in revisions} != expected_targets:
        gaps.append("The catalog is missing reviewed amendment targets.")
    if not gaps and any(not matches_reviewed_revision(row) for row in revisions):
        gaps.append("Amendment evidence could not be verified against the pinned source.")
    if not gaps and any(row["prior_edition"] not in sources for row in revisions):
        gaps.append("The catalog is missing a predecessor revision.")

    changes = []
    if revisions and not gaps:
        by_provision = {}
        for dep in dependencies:
            by_provision.setdefault(dep["provision_id"], []).append(dep)
        if verify_projection:
            gaps.extend(_projection_gaps(revisions, by_provision))
        if not gaps:
            changes = [
                {
                    "provision_id": row["provision_id"],
                    "provision": PROVISIONS[row["provision_id"]],
                    "revision_id": row["id"],
                    "predecessor_id": row["predecessor_id"],
                    "evidence": row["evidence"],
                    "dependents": by_provision.get(row["provision_id"], []),
                }
                for row in revisions
            ]

    return {
        "status": "evidence_gap" if gaps else "supported",
        "edition_id": edition_id,
        "source": sources.get(edition_id),
        "changes": changes,
        "gaps": gaps,
    }


def _projection_gaps(revisions, by_provision):
    expected = {
        (row["id"], row["predecessor_id"], dep["policy_id"])
        for row in revisions
        for dep in by_provision.get(row["provision_id"], [{"policy_id": None}])
    }
    try:
        with connect_graph() as driver:
            links = graph_impact(driver, [row["id"] for row in revisions])
    except (OSError, DriverError, Neo4jError):
        return ["The lineage graph is unavailable."]
    if links != expected:
        return ["The verified impact links are incomplete. Rebuild the graph from the catalog."]
    return []
