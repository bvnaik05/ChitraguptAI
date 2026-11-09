from importlib.metadata import version

from corpus.catalog import connect
from corpus.extract import extract_native, read_native_snapshot, run_extraction
from corpus.lineage_catalog import CORPUS, SOURCES, import_edition
from corpus.search import PUBLIC_CHECKSUM, public_native_run


def seed_public_catalog(connection):
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(4981036)")
        _apply(connection, "catalog.sql", "lineage.sql")
        for edition in SOURCES:
            import_edition(connection, edition)
        _apply(connection, "extraction.sql", "review.sql", "lineage-impact.sql",
               "publication.sql", "review_cases.sql", "workspace.sql")

        run = public_native_run(connection)
        if run is not None:
            if run["status"] != "ready":
                raise ValueError("The pilot requires a complete native extraction.")
            read_native_snapshot(run)
            return run["id"]

        run_id, status, _ = run_extraction(
            connection, PUBLIC_CHECKSUM, "native", version("pypdfium2"), extract_native
        )
        if status != "ready":
            raise ValueError("The pinned public PDF did not yield a complete native extraction.")
        return run_id


def _apply(connection, *schemas):
    for schema in schemas:
        connection.execute((CORPUS / schema).read_text(encoding="utf-8"))


if __name__ == "__main__":
    with connect(connect_timeout=5) as connection:
        run_id = seed_public_catalog(connection)
    print(f"Seeded {len(SOURCES)} pinned public editions. Native extraction: {run_id}.")
