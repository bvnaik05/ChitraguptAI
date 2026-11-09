import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from importlib.metadata import version
from math import ceil
from platform import machine, python_version
from time import perf_counter
from urllib.parse import urlencode

from corpus.evaluate_search import LIMIT, score
from corpus.lineage_catalog import CORPUS, SOURCES
from corpus.local_service import request_json
from corpus.search_index import active_snapshot, opensearch


SEARCH_CONCURRENCY = 10
SEARCH_ROUNDS = 5
BUDGET_SECONDS = {"search": 1, "answer": 8, "investigate": 20}


def evaluate(port):
    fixture = (CORPUS / "pilot-queries.json").read_bytes()
    cases = json.loads(fixture)
    run = partial(_run_case, port)
    search = [case for case in cases if case["route"] == "search"]
    with ThreadPoolExecutor(SEARCH_CONCURRENCY) as pool:
        list(pool.map(run, search))
        search_runs = list(pool.map(run, search * SEARCH_ROUNDS))

    other = [case for case in cases if case["route"] != "search"]
    for case in other:
        run(case)
    other_runs = [run(case) for case in other]
    results = search_runs[:len(search)] + other_runs
    groups = Counter(result.get("group", result["route"]) for result in results)
    passed = Counter(result.get("group", result["route"]) for result in results if result["passed"])
    index, metadata = active_snapshot()
    return {
        "fixture_sha256": sha256(fixture).hexdigest(),
        "corpus_sha256": {edition: source["sha256"] for edition, source in SOURCES.items()},
        "runtime": {"python": python_version(), "architecture": machine(), "langgraph": version("langgraph")},
        "search": {"stage": "bm25", "k": LIMIT, "index": index, "snapshot": metadata,
                   "opensearch": opensearch("/")["version"]["number"],
                   "passages": opensearch(f"/{index}/_count")["count"],
                   "concurrency": SEARCH_CONCURRENCY},
        "model": {"generator": None, "embedding": None, "reranker": None, "paid_model_calls": 0},
        "latency": _latencies(search_runs + other_runs),
        "quality_by_group": {group: {"passed": passed[group], "total": total} for group, total in groups.items()},
        "passed": sum(result["passed"] for result in results),
        "total": len(results),
        "cases": results,
    }


def _run_case(port, case):
    route = case["route"]
    started = perf_counter()
    if route == "search":
        params = urlencode({"q": case["question"], "limit": LIMIT})
        hits = request_json(port, f"/search?{params}")
        ranks = score(hits, case["evidence"])
        result = {"group": case["group"], "ranks": ranks, "passed": None not in ranks}
    else:
        response = request_json(port, f"/{route}", "POST", {"question": case["question"]}, timeout=25)
        result = _check_response(case, response)
    return {"id": case["id"], "route": route, "seconds": perf_counter() - started, **result}


def _check_response(case, response):
    citations = response["citations"]
    status = response["status"]
    passed = status == case["status"]
    if case["route"] == "investigate":
        ids = [citation["id"] for citation in citations]
        steps = [step["step"] for step in response["trace"]["tools"]]
        return {"status": status, "citations": ids, "steps": steps,
                "passed": passed and ids == case["evidence"] and steps == case["steps"]}

    gold = case["evidence"]
    ranks = score([{"page": item["page"], "text": item["quote"]} for item in citations], gold)
    pages = [citation["page"] for citation in citations]
    basis = response["basis"]
    return {"status": status, "basis": basis, "pages": pages,
            "passed": passed and basis == case["basis"] and bool(pages) == bool(gold) and None not in ranks}


def _latencies(results):
    latency = {}
    for route, budget in BUDGET_SECONDS.items():
        durations = sorted(row["seconds"] for row in results if row["route"] == route)
        p95 = durations[ceil(0.95 * len(durations)) - 1]
        latency[route] = {"samples": len(durations), "p95_seconds": round(p95, 3),
                          "budget_seconds": budget, "within_budget": p95 < budget}
    return latency


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measure warm pilot latency and held-out public evidence quality.")
    parser.add_argument("--port", type=int, default=8000)
    report = evaluate(parser.parse_args().port)
    print(json.dumps(report, indent=2))
    quality_passed = all(case["passed"] for case in report["cases"] if case["route"] != "search")
    latency_passed = all(route["within_budget"] for route in report["latency"].values())
    raise SystemExit(not (quality_passed and latency_passed))
