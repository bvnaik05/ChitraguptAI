import json
from hashlib import sha256
from time import perf_counter

from corpus.answer import answer_question
from corpus.evaluate_search import matches
from corpus.import_source import ROOT
from corpus.model_runtime import GENERATOR_MODEL
from corpus.search import PUBLIC_CHECKSUM


def evaluate():
    fixture = (ROOT / "corpus" / "answer-queries.json").read_bytes()
    cases = []
    for case in json.loads(fixture):
        start = perf_counter()
        answer = answer_question(case["question"])
        citations = [{"page": item.page, "text": item.quote} for item in answer.citations]
        found = all(any(matches(hit, span) for hit in citations) for span in case["evidence"])
        passed = answer.status == case["status"] and found and bool(citations) == bool(case["evidence"])
        cases.append({
            "id": case["id"], "status": answer.status, "expected_status": case["status"],
            "passed": passed, "basis": answer.basis, "pages": [item.page for item in answer.citations],
            "seconds": round(perf_counter() - start, 3),
        })
    return {
        "configured_generator": GENERATOR_MODEL,
        "corpus_sha256": PUBLIC_CHECKSUM,
        "fixture_sha256": sha256(fixture).hexdigest(),
        "cases": cases,
    }


if __name__ == "__main__":
    report = evaluate()
    print(json.dumps(report, indent=2))
    raise SystemExit(not all(case["passed"] for case in report["cases"]))
