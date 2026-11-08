import json
from collections import defaultdict
from hashlib import sha256

from corpus.catalog import connect
from corpus.import_source import ROOT
from corpus.ranked_search import RERANK_SHORTLIST, fuse, parallel_search
from corpus.search import PUBLIC_CHECKSUM, lookup_identifier
from corpus.search_index import dense_snapshot, opensearch
from corpus.search_models import rerank, reranker_model


LIMIT = 5
STAGES = ("bm25", "dense", "hybrid", "reranked")


def score(hits, evidence):
    ranks = [
        next((rank for rank, hit in enumerate(hits, 1) if matches(hit, span)), None)
        for span in evidence
    ]
    return ranks


def matches(hit, span):
    text = " ".join(hit["text"].casefold().split())
    return hit["page"] == span["page"] and all(term.casefold() in text for term in span["terms"])


def evaluate():
    fixture = (ROOT / "corpus" / "search-queries.json").read_bytes()
    index, metadata = dense_snapshot()
    cases, groups = [], defaultdict(list)
    with connect() as connection:
        for case in json.loads(fixture):
            result = _evaluate_case(connection, case, index)
            cases.append(result)
            if result["ranks"]:
                groups[case["group"]].append(result)
    return {
        "corpus_sha256": PUBLIC_CHECKSUM,
        "index": index,
        "opensearch": opensearch("/")["version"]["number"],
        "fixture_sha256": sha256(fixture).hexdigest(),
        **metadata,
        "reranker": reranker_model(),
        "k": LIMIT,
        "overall": _metrics([case for case in cases if case["ranks"]]),
        "by_group": {group: _metrics(rows) for group, rows in groups.items()},
        "cases": cases,
    }


def _evaluate_case(connection, case, index):
    query, gold = case["query"], case["evidence"]
    exact = lookup_identifier(connection, query)
    exact_evidence = exact["evidence"] if exact else None
    if case["group"] == "identifier" and (not exact_evidence or exact_evidence.page != gold[0]["page"]):
        raise ValueError(f"The exact lookup failed for {case['id']}.")
    if not gold and exact is not None:
        raise ValueError(f"Exact lookup returned evidence for {case['id']}.")
    keyword, dense = parallel_search(query, index)
    fused = fuse(keyword, dense, RERANK_SHORTLIST)
    stages = dict(zip(STAGES, (keyword, dense, fused, rerank(query, fused)), strict=True))
    return {
        "id": case["id"],
        "group": case["group"],
        "exact_page": exact_evidence.page if exact_evidence else None,
        "ranks": {name: score(hits[:LIMIT], gold) for name, hits in stages.items()} if gold else {},
        "candidate_counts": {name: len(hits[:LIMIT]) for name, hits in stages.items()},
    }


def _metrics(cases):
    report = {}
    for stage in STAGES:
        ranks = [case["ranks"][stage] for case in cases]
        found = [[rank for rank in row if rank is not None] for row in ranks]
        hits = sum(map(len, found))
        expected = sum(map(len, ranks))
        report[stage] = {
            "found": hits,
            "expected": expected,
            "recall": round(hits / expected, 3),
            "mrr": round(sum(1 / min(row) for row in found if row) / len(cases), 3),
        }
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
