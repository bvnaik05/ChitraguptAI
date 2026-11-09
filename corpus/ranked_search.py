from concurrent.futures import ThreadPoolExecutor

from corpus.catalog import connect
from corpus.evidence import indexed_pages, verified_passage
from corpus.search import page_url
from corpus.search_index import active_snapshot, dense_search, dense_snapshot, keyword_search, passage_id
from corpus.search_models import rerank


CANDIDATES = 20
RERANK_SHORTLIST = 12
RRF_K = 60


def ranked_search(query, limit, stage):
    index, metadata = active_snapshot() if stage == "bm25" else dense_snapshot()
    if stage == "bm25":
        return _public_passages(keyword_search(query, limit, index), metadata)
    if stage == "dense":
        return _public_passages(dense_search(query, limit, index), metadata)
    keyword, dense = parallel_search(query, index)
    verified = _public_passages([*keyword, *dense], metadata)
    keyword, dense = verified[:len(keyword)], verified[len(keyword):]
    if stage == "reranked":
        passages = fuse(keyword, dense, max(limit, RERANK_SHORTLIST))
        return rerank(query, passages)[:limit]
    return fuse(keyword, dense, limit)


def _public_passages(candidates, metadata):
    if not candidates:
        return []
    with connect(connect_timeout=3, options="-c statement_timeout=3000") as connection:
        pages = {page["page"]: page["text"] for page in indexed_pages(connection, metadata)}
    passages = []
    for hit in candidates:
        try:
            verified_passage(hit, pages)
            page, start, end, raw = (hit[key] for key in ("page", "start", "end", "text"))
        except (KeyError, TypeError) as error:
            raise OSError("The search index returned an invalid passage.") from error
        checksum = hit["sha256"]
        passages.append({
            "id": passage_id(page, start, end, raw), "sha256": checksum, "page": page,
            "start": start, "end": end, "text": raw, "page_url": page_url(page),
        })
    return passages


def parallel_search(query, index):
    with ThreadPoolExecutor(max_workers=1) as executor:
        dense = executor.submit(dense_search, query, CANDIDATES, index)
        keyword = keyword_search(query, CANDIDATES, index)
        return keyword, dense.result()


def fuse(keyword, dense, limit):
    passages = {}
    scores = {}
    for ranking in (keyword, dense):
        for rank, passage in enumerate(ranking, 1):
            hit_id = passage["id"]
            passages[hit_id] = passage
            scores[hit_id] = scores.get(hit_id, 0) + 1 / (RRF_K + rank)
    order = sorted(scores, key=lambda hit_id: (-scores[hit_id], hit_id))
    return [passages[hit_id] for hit_id in order[:limit]]
