import argparse
from uuid import UUID, uuid4

from corpus.catalog import connect
from corpus.lineage_catalog import CORPUS, SOURCES, read_reviewed_revision, read_reviewed_source


PUBLICATION_LOCK = 4981035


def publish_edition(connection, edition_id: str) -> UUID:
    if edition_id not in SOURCES:
        raise ValueError("Unknown reviewed public edition.")
    source = SOURCES[edition_id]
    read_reviewed_source(edition_id)
    reviewed = [read_reviewed_revision(edition_id, item["provision"]) for item in source["revisions"]]

    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (PUBLICATION_LOCK,))
        registered = connection.execute(
            "SELECT sha256 FROM lineage_source WHERE edition_id = %s", (edition_id,),
        ).fetchone()
        if registered is None or registered["sha256"] != source["sha256"]:
            raise ValueError("Import the pinned reviewed edition before publication.")

        rows = connection.execute(
            """SELECT id, provision_id, edition_id, first_year, end_year, predecessor_id, evidence
               FROM lineage_revision WHERE edition_id = %s ORDER BY id""",
            (edition_id,),
        ).fetchall()
        expected = sorted((*item[:-1], item[-1].obj) for item in reviewed)
        if [tuple(row.values()) for row in rows] != expected:
            raise ValueError("The catalog revisions differ from the pinned reviewed edition.")

        connection.execute(
            """INSERT INTO edition_publication (id, edition_id, source_sha256) VALUES (%s, %s, %s)
               ON CONFLICT (edition_id) DO NOTHING""",
            (uuid4(), edition_id, source["sha256"]),
        )
        publication = connection.execute(
            "SELECT id, source_sha256 FROM edition_publication WHERE edition_id = %s", (edition_id,),
        ).fetchone()
        if publication["source_sha256"] != source["sha256"]:
            raise ValueError("This edition already has a different approved source.")

        publication_id = publication["id"]
        connection.execute(
            "INSERT INTO publication_outbox (publication_id) VALUES (%s) ON CONFLICT DO NOTHING",
            (publication_id,),
        )
    return publication_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Approve a reviewed public edition for local event publication.")
    parser.add_argument("edition_id", choices=SOURCES)
    args = parser.parse_args()
    try:
        with connect(connect_timeout=3, options="-c statement_timeout=10000") as connection:
            connection.execute((CORPUS / "publication.sql").read_text(encoding="utf-8"))
            publication_id = publish_edition(connection, args.edition_id)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(publication_id)
