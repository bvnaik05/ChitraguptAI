from concurrent.futures import ThreadPoolExecutor

from corpus.search_index import dense_search, dense_snapshot, keyword_search
from corpus.search_models import rerank


CANDIDATES = 20
RERANK_SHORTLIST = 12
RRF_K = 60


def ranked_search(query, limit, stage):
    if stage == "bm25":
        return keyword_search(query, limit)
    if stage == "dense":
        return dense_search(query, limit)
    index, _ = dense_snapshot()
    keyword, dense = parallel_search(query, index)
    if stage == "reranked":
        return rerank(query, fuse(keyword, dense, max(limit, RERANK_SHORTLIST)))[:limit]
    return fuse(keyword, dense, limit)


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
