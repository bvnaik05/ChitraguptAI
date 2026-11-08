import re
from hashlib import sha256

from pydantic import BaseModel

from corpus.catalog import connect
from corpus.extract import read_native_snapshot
from corpus.ranked_search import ranked_search
from corpus.search import PUBLIC_CHECKSUM, page_url, public_native_run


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
    hits = ranked_search(question, PASSAGE_LIMIT, "bm25")
    if not hits:
        return []
    with connect() as connection:
        run = public_native_run(connection)
    if run is None:
        raise OSError("The public native extraction is missing.")
    _, pages = read_native_snapshot(run)
    return evidence_packet(hits, {page["page"]: page["text"] for page in pages})


def evidence_packet(hits, pages):
    citations = {}
    for hit in hits[:PASSAGE_LIMIT]:
        page = hit["page"]
        start, end = hit["start"], hit["end"]
        text = pages.get(page, "")
        if (
            hit["sha256"] != PUBLIC_CHECKSUM
            or not 0 <= start < end <= len(text)
            or text[start:end] != hit["text"]
        ):
            raise OSError("The search index does not match the public source text.")
        for span_start, span_end in _sentence_spans(text, start, end):
            raw = text[span_start:span_end]
            digest = sha256(raw.encode()).hexdigest()[:16]
            key = f"{PUBLIC_CHECKSUM}:{page}:{span_start}:{span_end}:{digest}"
            citations[key] = Citation(
                id=key, sha256=PUBLIC_CHECKSUM, page=page, start=span_start, end=span_end,
                quote=" ".join(raw.split()), page_url=page_url(page),
            )
    return list(citations.values())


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
