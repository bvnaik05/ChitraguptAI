import argparse
import json
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from corpus.local_service import request_json


def evaluate(port: int) -> dict:
    directory = Path(__file__).parent
    fixture = (directory / "investigation-queries.json").read_bytes()
    sources = json.loads((directory / "lineage-corpus.json").read_text(encoding="utf-8"))["sources"]
    results = []
    for case in json.loads(fixture):
        response = request_json(port, "/investigate", "POST", {"question": case["question"]}, timeout=25)
        trace = response["trace"]
        evidence = [citation["id"] for citation in response["citations"]]
        steps = [tool["step"] for tool in trace["tools"]]
        passed = (
            response["status"] == case["status"] and trace["intent"] == case["intent"]
            and evidence == case["evidence"] and steps == case["steps"]
        )
        results.append({
            "id": case["id"], "passed": passed, "status": response["status"], "intent": trace["intent"],
            "steps": steps, "evidence": evidence, "elapsed_ms": trace["elapsed_ms"],
        })
    return {
        "fixture_sha256": sha256(fixture).hexdigest(),
        "corpus_sha256": {edition: source["sha256"] for edition, source in sources.items()},
        "langgraph": version("langgraph"),
        "generator": None,
        "passed": sum(case["passed"] for case in results),
        "total": len(results),
        "cases": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check reviewed investigation outcomes against a local API.")
    parser.add_argument("--port", type=int, default=8000)
    report = evaluate(parser.parse_args().port)
    print(json.dumps(report, indent=2))
    raise SystemExit(report["passed"] != report["total"])
