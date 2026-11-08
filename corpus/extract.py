import argparse
import hashlib
import json
from contextlib import closing
from importlib.metadata import version
from uuid import uuid4

import pypdfium2 as pdfium

from corpus.catalog import artifact_directory, connect
from corpus.import_source import EDITION_ID, ROOT


MAX_PAGES = 150


class NativeEvidenceUnavailable(OSError):
    pass


def read_native_snapshot(run):
    path = artifact_directory(run["sha256"]) / f"{run['id']}.json"
    try:
        data = path.read_bytes()
        pages = json.loads(data)["pages"]
        numbers = set()
        for page in pages:
            number = page["page"]
            if type(number) is not int or not 1 <= number <= MAX_PAGES or number in numbers:
                raise ValueError("Invalid physical page number.")
            if not isinstance(page["text"], str):
                raise ValueError("Invalid page text.")
            numbers.add(number)
        if not numbers:
            raise ValueError("No physical pages.")
    except (OSError, TypeError, ValueError, KeyError) as error:
        raise NativeEvidenceUnavailable("The native extraction could not be read.") from error
    return data, pages


def extract_native(path):
    with pdfium.PdfDocument(path) as document:
        if not 1 <= len(document) <= MAX_PAGES:
            raise ValueError(f"Expected 1 to {MAX_PAGES} PDF pages.")

        pages = []
        for index in range(len(document)):
            with closing(document[index]) as page, closing(page.get_textpage()) as text_page:
                # Bounded extraction retains full Unicode text on each physical page.
                text = text_page.get_text_bounded().replace("\x00", "").strip()
                pages.append({
                    "page": index + 1,
                    "label": document.get_page_label(index) or None,
                    "text": text,
                })

    missing = sum(not page["text"] for page in pages)
    if missing:
        return "needs_ocr", f"{missing} page(s) have no native text.", {"pages": pages}
    return "ready", None, {"pages": pages}


def run_extraction(connection, checksum, method, parser_version, extract):
    directory = artifact_directory(checksum)
    source = connection.execute(
        "SELECT 1 FROM source_artifact WHERE edition_id = %s AND sha256 = %s",
        (EDITION_ID, checksum),
    ).fetchone()
    if source is None:
        raise ValueError("Register this source version before extracting it.")

    run_id = uuid4()
    try:
        path = directory / "source.pdf"
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError("The source file checksum does not match its version.")
        status, detail, result = extract(path)
        (directory / f"{run_id}.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
    except (OSError, ValueError, pdfium.PdfiumError) as error:
        status, detail = "failed", str(error)

    connection.execute(
        "INSERT INTO extraction VALUES (%s, %s, %s, %s, %s, %s, %s, DEFAULT)",
        (run_id, EDITION_ID, checksum, method, parser_version, status, detail),
    )
    return run_id, status, detail


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract text by physical PDF page.")
    parser.add_argument("checksum")
    args = parser.parse_args()
    with connect() as connection:
        connection.execute((ROOT / "corpus" / "extraction.sql").read_text(encoding="utf-8"))
        run_id, status, detail = run_extraction(
            connection, args.checksum, "native", version("pypdfium2"), extract_native
        )
    print(run_id, status, detail or "")
    raise SystemExit(status == "failed")
