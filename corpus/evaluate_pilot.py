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
from corpus.local_service import LocalServiceHTTPError, request_json
from corpus.search_index import active_snapshot, opensearch


SEARCH_CONCURRENCY = 10
SEARCH_ROUNDS = 5
BUDGET_SECONDS = {"search": 1, "answer": 8, "investigate": 20}


def evaluate(port):
    fixture = (CORPUS / "pilot-queries.json").read_bytes()
    cases = json.loads(fixture)
    snapshot = _search_snapshot()
    run = partial(_run_case, port)
    search = [case for case in cases if case["route"] == "search"]
    with ThreadPoolExecutor(SEARCH_CONCURRENCY) as pool:
        warmup = list(pool.map(run, search))
        search_runs = []
        if any(row.get("status") != "dependency_error" for row in warmup):
            search_runs = list(pool.map(run, search * SEARCH_ROUNDS))

    other = [case for case in cases if case["route"] != "search"]
    for case in other:
        run(case)
    other_runs = [run(case) for case in other]
    results = (search_runs[:len(search)] or warmup) + other_runs
    groups = Counter(result["group"] for result in results)
    passed = Counter(result["group"] for result in results if result["passed"])
    return {
        "fixture_sha256": sha256(fixture).hexdigest(),
        "corpus_sha256": {edition: source["sha256"] for edition, source in SOURCES.items()},
        "runtime": {"python": python_version(), "architecture": machine(), "langgraph": version("langgraph")},
        "search": _verify_search_snapshot(snapshot),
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
    try:
        result = _request_case(port, case)
    except OSError as error:
        result = {"status": "dependency_error", "passed": False}
        if isinstance(error, LocalServiceHTTPError):
            result["http_status"] = error.status
    return {"id": case["id"], "route": route, "group": case.get("group", route),
            "seconds": perf_counter() - started, **result}


def _request_case(port, case):
    route = case["route"]
    if route == "search":
        params = urlencode({"q": case["question"], "limit": LIMIT})
        hits = request_json(port, f"/search?{params}")
        ranks = score(hits, case["evidence"])
        return {"ranks": ranks, "passed": None not in ranks}
    response = request_json(port, f"/{route}", "POST", {"question": case["question"]}, timeout=25)
    return _check_response(case, response)


def _search_snapshot():
    profile = {"stage": "bm25", "k": LIMIT, "concurrency": SEARCH_CONCURRENCY}
    try:
        index, metadata = active_snapshot()
        return {**profile, "index": index, "snapshot": metadata,
                "opensearch": opensearch("/")["version"]["number"],
                "passages": opensearch(f"/{index}/_count")["count"]}
    except OSError:
        return {**profile, "status": "dependency_error"}


def _verify_search_snapshot(snapshot):
    if "index" not in snapshot:
        return snapshot
    try:
        current = active_snapshot()
    except OSError:
        return {**snapshot, "status": "dependency_error"}
    if current != (snapshot["index"], snapshot["snapshot"]):
        return {**snapshot, "status": "snapshot_changed"}
    return snapshot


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
        samples = [row for row in results if row["route"] == route]
        durations = sorted(row["seconds"] for row in samples if row.get("status") != "dependency_error")
        p95 = durations[ceil(0.95 * len(durations)) - 1] if durations else None
        failures = len(samples) - len(durations)
        latency[route] = {"samples": len(samples), "dependency_errors": failures,
                          "p95_seconds": round(p95, 3) if p95 is not None else None,
                          "budget_seconds": budget,
                          "within_budget": p95 is not None and failures == 0 and p95 < budget}
    return latency


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measure warm pilot latency and held-out public evidence quality.")
    parser.add_argument("--port", type=int, default=8000)
    report = evaluate(parser.parse_args().port)
    print(json.dumps(report, indent=2))
    quality_passed = all(case["passed"] for case in report["cases"] if case["route"] != "search")
    latency_passed = all(route["within_budget"] for route in report["latency"].values())
    raise SystemExit(not (quality_passed and latency_passed and "status" not in report["search"]))
