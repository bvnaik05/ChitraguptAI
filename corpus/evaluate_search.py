import argparse
import json
from collections import defaultdict
from hashlib import sha256

from corpus.catalog import connect
from corpus.import_source import ROOT
from corpus.ranked_search import RERANK_SHORTLIST, fuse, parallel_search
from corpus.search import PUBLIC_CHECKSUM, lookup_identifier
from corpus.search_index import active_snapshot, dense_snapshot, keyword_search, opensearch
from corpus.search_models import rerank, reranker_model


LIMIT = 5
STAGES = ("bm25", "dense", "hybrid", "reranked")


def score(hits, evidence):
    ranks = [
        next((rank for rank, hit in enumerate(hits, 1) if matches(hit, span)), None)
        for span in evidence
    ]
    return ranks


def retrieval_metrics(ranks):
    found = [[rank for rank in row if rank is not None] for row in ranks]
    hits = sum(map(len, found))
    expected = sum(map(len, ranks))
    return {
        "found": hits,
        "expected": expected,
        "recall": round(hits / expected, 3),
        "mrr": round(sum(1 / min(row) for row in found if row) / len(ranks), 3),
    }


def matches(hit, span):
    if "sha256" in span and hit.get("sha256") != span["sha256"]:
        return False
    text = " ".join(hit["text"].casefold().split())
    return hit["page"] == span["page"] and all(term.casefold() in text for term in span["terms"])


def evaluate(bm25_only=False):
    fixture = (ROOT / "corpus" / "search-queries.json").read_bytes()
    index, metadata = active_snapshot() if bm25_only else dense_snapshot()
    stages = ("bm25",) if bm25_only else STAGES
    cases, groups = [], defaultdict(list)
    with connect() as connection:
        for case in json.loads(fixture):
            result = _evaluate_case(connection, case, index, bm25_only)
            cases.append(result)
            if result["ranks"]:
                groups[case["group"]].append(result)
    return {
        "corpus_sha256": PUBLIC_CHECKSUM,
        "index": index,
        "opensearch": opensearch("/")["version"]["number"],
        "fixture_sha256": sha256(fixture).hexdigest(),
        **metadata,
        "reranker": None if bm25_only else reranker_model(),
        "k": LIMIT,
        "overall": _metrics([case for case in cases if case["ranks"]], stages),
        "by_group": {group: _metrics(rows, stages) for group, rows in groups.items()},
        "cases": cases,
    }


def _evaluate_case(connection, case, index, bm25_only):
    query, gold = case["query"], case["evidence"]
    exact = lookup_identifier(connection, query)
    exact_evidence = exact["evidence"] if exact else None
    if case["group"] == "identifier" and (not exact_evidence or exact_evidence.page != gold[0]["page"]):
        raise ValueError(f"The exact lookup failed for {case['id']}.")
    if not gold and exact is not None:
        raise ValueError(f"Exact lookup returned evidence for {case['id']}.")
    if bm25_only:
        stages = {"bm25": keyword_search(query, LIMIT, index)}
    else:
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


def _metrics(cases, stages):
    return {stage: retrieval_metrics([case["ranks"][stage] for case in cases]) for stage in stages}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measure public evidence recall and rank on labeled queries.")
    parser.add_argument("--bm25-only", action="store_true", help="Run the baseline without either retrieval model.")
    print(json.dumps(evaluate(parser.parse_args().bm25_only), indent=2))
