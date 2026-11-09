import argparse
import json
import re
from contextlib import closing
from hashlib import sha256
from html import unescape

import pypdfium2 as pdfium
from psycopg.types.json import Jsonb

from corpus.catalog import connect, register_artifact
from corpus.extract import pdf_lock
from corpus.import_source import ARTIFACT_ROOT, MAX_BYTES, ROOT, fetch_source, save_artifact


CORPUS = ROOT / "corpus"
LINEAGE = json.loads((CORPUS / "lineage-corpus.json").read_text(encoding="utf-8"))
PROVISIONS = LINEAGE["provisions"]
SOURCES = LINEAGE["sources"]


def import_edition(connection, edition_id):
    source = SOURCES[edition_id]
    manifest = json.loads((CORPUS / "sources.json").read_text(encoding="utf-8"))
    edition = next(item for item in manifest["editions"] if item["id"] == edition_id)
    directory = ARTIFACT_ROOT / edition_id
    extension = source["format"]
    try:
        data = read_reviewed_source(edition_id)
    except FileNotFoundError:
        data = fetch_source(edition["source_url"])
        _verify_source(data, edition_id)
    revisions = _read_revisions(data, edition_id, source)
    version = save_artifact(data, edition["source_url"], directory, edition_id, extension)
    metadata = json.loads((version / "metadata.json").read_text(encoding="utf-8"))
    if any(metadata.get(key) != value for key, value in (
        ("edition_id", edition_id), ("sha256", source["sha256"]),
        ("file_version", source["sha256"]), ("source_url", edition["source_url"]),
    )):
        raise ValueError("The saved artifact metadata does not match the reviewed edition.")
    with connection.transaction():
        register_artifact(connection, manifest, edition, metadata)
        connection.execute(
            """INSERT INTO lineage_source VALUES (%s, %s, %s, %s)
               ON CONFLICT (edition_id) DO NOTHING""",
            (edition_id, source["sha256"], source["locator"], source.get("gazette_date")),
        )
        with connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO lineage_provision VALUES (%s, %s) ON CONFLICT DO NOTHING",
                list(PROVISIONS.items()),
            )
            cursor.executemany(
                """INSERT INTO lineage_revision VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO NOTHING""",
                revisions,
            )
    return version


def source_path(edition_id):
    source = SOURCES[edition_id]
    return ARTIFACT_ROOT / edition_id / source["sha256"] / f"source.{source['format']}"


def read_reviewed_source(edition_id):
    with source_path(edition_id).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    _verify_source(data, edition_id)
    return data


def read_reviewed_revision(edition_id, provision_id):
    source = SOURCES[edition_id]
    item = next(item for item in source["revisions"] if item["provision"] == provision_id)
    data = read_reviewed_source(edition_id)
    with pdf_lock:
        return _read_revisions(data, edition_id, {**source, "revisions": [item]})[0]


def matches_reviewed_revision(row):
    keys = ("id", "provision_id", "edition_id", "first_year", "end_year", "predecessor_id")
    try:
        expected = read_reviewed_revision(row["edition_id"], row["provision_id"])
        return tuple(row[key] for key in keys) == expected[:-1] and row["evidence"] == expected[-1].obj
    except (KeyError, StopIteration, OSError, ValueError, pdfium.PdfiumError):
        return False


def _verify_source(data, edition_id):
    if len(data) > MAX_BYTES or sha256(data).hexdigest() != SOURCES[edition_id]["sha256"]:
        raise ValueError(f"{edition_id} differs from the reviewed source version.")


def _read_revisions(data, edition_id, source):
    if source["format"] == "pdf":
        with pdfium.PdfDocument(data) as document:
            pages = {item["page"] for item in source["revisions"]}
            texts = {page: _pdf_text(document, page) for page in pages}
    else:
        blocks = re.findall(r"<code>(.*?)</code>", data.decode("utf-8"), re.DOTALL)
        if len(blocks) != 1:
            raise ValueError(f"Expected one compendium text block in {edition_id}.")
        texts = {None: unescape(blocks[0])}
    return [
        _revision_row(edition_id, source, item, texts[item.get("page")])
        for item in source["revisions"]
    ]


def _revision_row(edition_id, source, item, raw_text):
    page = item.get("page")
    text = " ".join(raw_text.split())
    start = text.index(item["start"])
    if text.count(item["start"]) != 1:
        raise ValueError(f"Ambiguous source span in {edition_id}, {item['locator']}.")
    end = text.index(item["end"], start + len(item["start"])) + len(item["end"])
    provision = item["provision"]
    first = source["first_year"]
    previous = item.get("previous_year")
    evidence = {
        "id": f"{source['sha256']}:{page or 'html'}:{start}:{end}",
        "page": page,
        "start": start,
        "end": end,
        "locator": item["locator"],
        "quote": text[start:end],
    }
    return (
        f"{provision}@{first}", provision, edition_id, first, item.get("end_year"),
        f"{provision}@{previous}" if previous else None, Jsonb(evidence),
    )


def _pdf_text(document, page):
    with closing(document[page - 1]) as pdf_page, closing(pdf_page.get_textpage()) as text:
        return text.get_text_range()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import reviewed public UGC editions.")
    parser.add_argument("edition", nargs="+", choices=list(SOURCES))
    args = parser.parse_args()
    with connect() as connection:
        for schema in ("catalog.sql", "lineage.sql"):
            connection.execute((CORPUS / schema).read_text(encoding="utf-8"))
        for edition_id in args.edition:
            print(import_edition(connection, edition_id))
        connection.execute((CORPUS / "lineage-impact.sql").read_text(encoding="utf-8"))
