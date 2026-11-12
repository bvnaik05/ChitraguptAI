import re
from hashlib import sha256
from uuid import UUID

from pydantic import BaseModel

from corpus.catalog import connect
from corpus.extract import NativeEvidenceUnavailable, read_native_snapshot, read_source_pdf
from corpus.search import PUBLIC_CHECKSUM, page_url, public_native_run, public_native_runs
from corpus.search_index import active_snapshot, keyword_search, passage_id


PASSAGE_LIMIT = 4
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?।])\s+(?=[A-Z(\u0900-\u097f])")


class Citation(BaseModel):
    id: str
    sha256: str
    page: int
    start: int
    end: int
    quote: str
    page_url: str


def retrieve_evidence(question):
    index, metadata = active_snapshot()
    hits = keyword_search(question, PASSAGE_LIMIT, index)
    if not hits:
        return []
    with connect() as connection:
        pages = indexed_pages(connection, metadata)
    return evidence_packet(hits, {page["page"]: page["text"] for page in pages})


def indexed_pages(connection, metadata):
    digest = metadata.get("extraction_sha256")
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise OSError("The active index has no verified extraction digest.")
    _verify_public_source()
    if "extraction_id" in metadata:
        try:
            run_id = UUID(metadata["extraction_id"])
        except (AttributeError, TypeError, ValueError) as error:
            raise OSError("The active index has an invalid extraction ID.") from error
        run = public_native_run(connection, run_id)
        if run is None:
            raise OSError("The indexed extraction is missing from the catalog.")
        return read_native_snapshot(run, digest)[1]

    # Older indexes identify the extraction by content hash only.
    for run in public_native_runs(connection):
        if run.get("snapshot_sha256") in (None, digest):
            try:
                return read_native_snapshot(run, digest)[1]
            except NativeEvidenceUnavailable:
                continue
    raise OSError("No verified extraction matches the active index.")


def reviewed_citation(page, start_text, end_text):
    with connect() as connection:
        run = public_native_run(connection)
    if run is None:
        raise OSError("The public native extraction is missing.")
    _verify_public_source()
    _, pages = read_native_snapshot(run)
    if page > len(pages):
        return None
    text = pages[page - 1]["text"]
    start = r"\s+".join(map(re.escape, start_text.split()))
    end = r"\s+".join(map(re.escape, end_text.split()))
    matches = list(re.finditer(start + r".{0,700}?" + end, text, re.DOTALL))
    return _citation(page, text, *matches[0].span()) if len(matches) == 1 else None


def evidence_packet(hits, pages):
    citations = {}
    for hit in hits[:PASSAGE_LIMIT]:
        text = verified_passage(hit, pages)
        page = hit["page"]
        start, end = hit["start"], hit["end"]
        for span_start, span_end in _sentence_spans(text, start, end):
            citation = _citation(page, text, span_start, span_end)
            citations[citation.id] = citation
    return list(citations.values())


def verified_passage(hit, pages, *, checksum=PUBLIC_CHECKSUM):
    page, start, end = (hit[key] for key in ("page", "start", "end"))
    if any(type(value) is not int for value in (page, start, end)):
        raise OSError("The search index returned invalid passage offsets.")
    text = pages.get(page, "")
    if (
        hit["sha256"] != checksum
        or not 0 <= start < end <= len(text)
        or text[start:end] != hit["text"]
    ):
        raise OSError("The search index does not match the public source text.")
    return text


def _verify_public_source():
    try:
        read_source_pdf(PUBLIC_CHECKSUM)
    except (OSError, ValueError) as error:
        raise OSError("The original PDF is unavailable.") from error


def _citation(page, text, start, end):
    raw = text[start:end]
    return Citation(
        id=passage_id(page, start, end, raw), sha256=PUBLIC_CHECKSUM, page=page, start=start, end=end,
        quote=" ".join(raw.split()), page_url=page_url(page),
    )


def _sentence_spans(text, start, end):
    cursor = start
    for boundary in [*SENTENCE_BOUNDARY.finditer(text, start, end), None]:
        stop = boundary.start() if boundary else end
        raw = text[cursor:stop]
        quote = raw.strip()
        if quote:
            span_start = cursor + len(raw) - len(raw.lstrip())
            yield span_start, span_start + len(quote)
        if boundary:
            cursor = boundary.end()
