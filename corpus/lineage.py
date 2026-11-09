from neo4j.exceptions import DriverError, Neo4jError

from corpus.lineage_catalog import PROVISIONS, SOURCES, matches_reviewed_revision, read_reviewed_source
from corpus.lineage_graph import connect_graph, graph_path


def clause_history(connection, provision_id, academic_year=None, *, verify_projection=True):
    # Read revision and source coverage in the same PostgreSQL snapshot.
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        sources = reviewed_sources(connection, academic_year)
        rows = connection.execute(
            """SELECT * FROM lineage_revision
               WHERE provision_id = %s AND (%s::integer IS NULL OR first_year <= %s)
               ORDER BY first_year DESC""",
            (provision_id, academic_year, academic_year),
        ).fetchall()

    revisions = [
        {**row, "source": sources[row["edition_id"]]}
        for row in rows if row["edition_id"] in sources and matches_reviewed_revision(row)
    ]
    missing = [edition for edition in expected_editions(academic_year) if edition not in sources]
    gaps = [f"Reviewed source unavailable: {edition}." for edition in missing]
    expected_ids = {
        f"{provision_id}@{SOURCES[edition]['first_year']}"
        for edition in expected_editions(academic_year)
        if edition in sources and any(item["provision"] == provision_id for item in SOURCES[edition]["revisions"])
    }
    if {row["id"] for row in revisions} != expected_ids:
        gaps.append("The catalog is missing or has unexpected reviewed revisions for this provision.")
    chain = []
    if revisions:
        ids = [row["id"] for row in revisions]
        predecessors = [row["predecessor_id"] for row in revisions]
        chain = ids
        try:
            if verify_projection:
                with connect_graph() as driver:
                    chain = graph_path(driver, provision_id, ids[0])
        except (OSError, DriverError, Neo4jError):
            chain = []
            gaps.append("The lineage graph is unavailable.")
        else:
            if chain != ids or predecessors != [*ids[1:], None]:
                detail = " Rebuild the graph from the catalog." if verify_projection else " Check the reviewed catalog."
                gaps.append("The verified amendment path is incomplete." + detail)
    else:
        gaps.append("No reviewed provision revision is available for this request.")

    applicable = None
    if academic_year is not None and revisions:
        candidate = revisions[0]
        if candidate["end_year"] is not None and academic_year >= candidate["end_year"]:
            gaps.append(f"No reviewed wording covers the academic year beginning {academic_year}.")
        elif not gaps:
            applicable = candidate

    return {
        "status": "evidence_gap" if gaps else "supported",
        "provision_id": provision_id,
        "provision": PROVISIONS[provision_id],
        "academic_year": academic_year,
        "applicable": applicable,
        "revisions": revisions,
        "amendments": [
            {"type": "AMENDS", "from": row["id"], "to": prior, "evidence_id": row["evidence"]["id"]}
            for row in revisions for newer, prior in zip(chain, chain[1:])
            if row["id"] == newer and row["predecessor_id"] == prior
        ],
        "reviewed_sources": list(sources.values()),
        "gaps": gaps,
    }


def reviewed_sources(connection, academic_year=None, *, editions=None):
    sources = {}
    for row in catalog_sources(connection, expected_editions(academic_year) if editions is None else editions):
        edition = row["edition_id"]
        try:
            read_reviewed_source(edition)
        except (OSError, ValueError):
            continue
        sources[edition] = {**row, "snapshot_url": f"/lineage/sources/{edition}/{row['sha256']}"}
    return sources


def catalog_sources(connection, editions):
    rows = connection.execute(
        """SELECT s.*, e.notification_date, e.notification_number, e.kind, i.issuer,
                  e.instrument_id, a.source_url, a.retrieved_at
           FROM lineage_source s JOIN edition e ON e.id = s.edition_id
           JOIN instrument i ON i.id = e.instrument_id
           JOIN source_artifact a ON a.edition_id = s.edition_id AND a.sha256 = s.sha256
           WHERE s.edition_id = ANY(%s) ORDER BY e.notification_date""",
        (editions,),
    ).fetchall()
    return [
        row
        for row in rows
        if row["sha256"] == SOURCES[row["edition_id"]]["sha256"]
    ]


def expected_editions(academic_year):
    return [
        edition for edition, item in SOURCES.items()
        if academic_year is None or item["first_year"] <= academic_year
    ]
