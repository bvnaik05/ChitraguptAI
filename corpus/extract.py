import argparse
import hashlib
import json
from contextlib import closing
from importlib.metadata import version
from threading import Lock
from uuid import uuid4

import pypdfium2 as pdfium

from corpus.catalog import artifact_directory, connect
from corpus.import_source import EDITION_ID, MAX_BYTES, ROOT


MAX_PAGES = 150
pdf_lock = Lock()


class NativeEvidenceUnavailable(OSError):
    pass


def read_native_snapshot(run, expected_digest=None):
    path = artifact_directory(run["sha256"]) / f"{run['id']}.json"
    try:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if expected_digest is not None and digest != expected_digest:
            raise ValueError("The extraction does not match the indexed snapshot.")
        pages = json.loads(data)["pages"]
        if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
            raise ValueError("Invalid physical page count.")
        for number, page in enumerate(pages, 1):
            if type(page["page"]) is not int or page["page"] != number:
                raise ValueError("Invalid physical page number.")
            if not isinstance(page["text"], str):
                raise ValueError("Invalid page text.")
        stored_digest = run.get("snapshot_sha256")
        if stored_digest is not None:
            if digest != stored_digest or len(pages) != run.get("page_count"):
                raise ValueError("The saved native extraction has changed.")
        else:
            # Old runs have no digest. Verify their text against the pinned PDF.
            _, _, original = extract_native(read_source_pdf(run["sha256"]))
            if pages != original["pages"]:
                raise ValueError("The old extraction does not match the pinned PDF. Extract it again.")
    except (OSError, TypeError, ValueError, KeyError, pdfium.PdfiumError) as error:
        raise NativeEvidenceUnavailable("The native extraction could not be read.") from error
    return data, pages


def read_source_pdf(checksum, *, edition_id=EDITION_ID):
    path = artifact_directory(checksum, edition_id=edition_id) / "source.pdf"
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("The source file checksum does not match its version.")
    return data


def extract_native(path):
    with pdf_lock, pdfium.PdfDocument(path) as document:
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
    snapshot_sha256 = page_count = None
    try:
        data = read_source_pdf(checksum)
        status, detail, result = extract(data if method == "native" else directory / "source.pdf")
        snapshot = json.dumps(result, ensure_ascii=False).encode("utf-8")
        (directory / f"{run_id}.json").write_bytes(snapshot)
        if method == "native":
            snapshot_sha256 = hashlib.sha256(snapshot).hexdigest()
            page_count = len(result["pages"])
    except (OSError, ValueError, pdfium.PdfiumError) as error:
        status, detail = "failed", str(error)

    connection.execute(
        """INSERT INTO extraction
           (id, edition_id, sha256, method, parser_version, status, detail, snapshot_sha256, page_count)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (run_id, EDITION_ID, checksum, method, parser_version, status, detail, snapshot_sha256, page_count),
    )
    return run_id, status, detail


def verify_existing_runs(connection, checksum):
    runs = connection.execute(
        """SELECT * FROM extraction
           WHERE edition_id = %s AND sha256 = %s AND method = 'native'
             AND status IN ('ready', 'needs_ocr') AND snapshot_sha256 IS NULL""",
        (EDITION_ID, checksum),
    ).fetchall()
    failed = []
    for run in runs:
        try:
            snapshot, pages = read_native_snapshot(run)
        except NativeEvidenceUnavailable:
            failed.append(run["id"])
            continue
        connection.execute(
            """UPDATE extraction SET snapshot_sha256 = %s, page_count = %s
               WHERE id = %s AND snapshot_sha256 IS NULL""",
            (hashlib.sha256(snapshot).hexdigest(), len(pages), run["id"]),
        )
    return len(runs) - len(failed), failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract text by physical PDF page.")
    parser.add_argument("checksum")
    parser.add_argument("--verify-existing", action="store_true", help="Verify old native runs and record their digests.")
    args = parser.parse_args()
    with connect() as connection:
        connection.execute((ROOT / "corpus" / "extraction.sql").read_text(encoding="utf-8"))
        if args.verify_existing:
            count, failed = verify_existing_runs(connection, args.checksum)
        else:
            run_id, status, detail = run_extraction(
                connection, args.checksum, "native", version("pypdfium2"), extract_native
            )
    if args.verify_existing:
        print(f"Verified {count} old native run(s).")
        for run_id in failed:
            print(f"Could not verify run {run_id}. Extract the source again.")
        raise SystemExit(bool(failed))
    print(run_id, status, detail or "")
    raise SystemExit(status == "failed")
