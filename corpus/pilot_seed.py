import os
from importlib.metadata import version
from re import fullmatch

from psycopg import sql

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


def grant_runtime_access(connection, password):
    if not fullmatch(r"[A-Za-z0-9_-]{24,128}", password):
        raise ValueError("Use a URL-safe pilot API password of 24 to 128 characters.")
    if connection.execute("SELECT 1 FROM pg_roles WHERE rolname = 'pilot_api'").fetchone() is None:
        connection.execute("CREATE ROLE pilot_api LOGIN")
    connection.execute(sql.SQL("ALTER ROLE pilot_api PASSWORD {}").format(sql.Literal(password)))
    _apply(connection, "pilot-grants.sql")


if __name__ == "__main__":
    with connect(connect_timeout=5) as connection:
        with connection.transaction():
            run_id = seed_public_catalog(connection)
            if password := os.environ.get("CHITRAGUPT_PILOT_API_PASSWORD"):
                grant_runtime_access(connection, password)
    print(f"Seeded {len(SOURCES)} pinned public editions. Native extraction: {run_id}.")
