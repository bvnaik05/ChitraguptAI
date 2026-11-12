import argparse
import hashlib
import json
import os
import re

import psycopg
from psycopg.rows import dict_row

from corpus.import_source import ARTIFACT_ROOT, EDITION_ID, ROOT


def connect(**options):
    dsn = os.environ.get("CHITRAGUPT_DATABASE_URL")
    if not dsn:
        raise psycopg.OperationalError("The local catalog is not configured.")
    return psycopg.connect(dsn, row_factory=dict_row, **options)


def artifact_directory(checksum: str, *, edition_id=EDITION_ID):
    if not re.fullmatch("[0-9a-f]{64}", checksum):
        raise ValueError("Expected a SHA-256 checksum.")
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", edition_id):
        raise ValueError("Expected a catalog edition ID.")
    return ARTIFACT_ROOT / edition_id / checksum


def register(connection, checksum: str):
    directory = artifact_directory(checksum)
    pdf = (directory / "source.pdf").read_bytes()
    if hashlib.sha256(pdf).hexdigest() != checksum:
        raise ValueError("The source file checksum does not match its version.")

    manifest = json.loads((ROOT / "corpus" / "sources.json").read_text(encoding="utf-8"))
    edition = next(entry for entry in manifest["editions"] if entry["id"] == EDITION_ID)
    metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    if (
        metadata["edition_id"] != EDITION_ID
        or metadata["sha256"] != checksum
        or metadata["file_version"] != checksum
        or metadata["source_url"] != edition["source_url"]
    ):
        raise ValueError("The source metadata does not match its edition or version.")
    register_artifact(connection, manifest, edition, metadata)


def register_artifact(connection, manifest, edition, metadata):
    with connection.transaction():
        connection.execute(
            "INSERT INTO instrument VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (manifest["instrument_id"], manifest["issuer"]),
        )
        connection.execute(
            """INSERT INTO edition VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT DO NOTHING""",
            (edition["id"], manifest["instrument_id"], edition["kind"],
             edition["notification_date"], edition["notification_number"]),
        )
        connection.execute(
            """INSERT INTO source_artifact VALUES (%s, %s, %s, %s)
               ON CONFLICT DO NOTHING""",
            (edition["id"], metadata["sha256"], metadata["source_url"], metadata["retrieved_at"]),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Register a saved UGC source version.")
    parser.add_argument("checksum")
    args = parser.parse_args()
    with connect() as connection:
        connection.execute((ROOT / "corpus" / "catalog.sql").read_text(encoding="utf-8"))
        register(connection, args.checksum)
    print(f"Registered {EDITION_ID}/{args.checksum}")
