"""Compare pinned multilingual retrieval with the verified Phase 9 benchmark."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import version
from itertools import batched
from math import ceil
from pathlib import Path
from time import perf_counter

from corpus.evaluate_expansion import FIXTURE, _load_questions, _metrics
from corpus.evaluate_pilot import SEARCH_CONCURRENCY
from corpus.evaluate_search import LIMIT, score
from corpus.evidence import verified_passage
from corpus.expansion_corpus import MANIFEST, load_pages, load_sources
from corpus.ranked_search import CANDIDATES, RRF_K, fuse
from corpus.search import PUBLIC_CHECKSUM
from corpus.search_index import dense_search, keyword_search, opensearch, page_passages, temporary_keyword_index
from corpus.search_models import embed_for_search, embedding_config


HINDI_FIXTURE = FIXTURE.with_name("expansion-hindi-queries.json")
STAGES = ("bm25", "dense", "hybrid")


def evaluate(baseline_path):
    import numpy as np

    if not (os.environ.get("CHITRAGUPT_E5_DIR") or os.environ.get("CHITRAGUPT_E5_BASE_DIR")):
        raise ValueError("Set CHITRAGUPT_E5_DIR or CHITRAGUPT_E5_BASE_DIR to the pinned model files.")
    baseline_bytes = baseline_path.read_bytes()
    baseline = json.loads(baseline_bytes)
    manifest, fixture, hindi = (path.read_bytes() for path in (MANIFEST, FIXTURE, HINDI_FIXTURE))
    fingerprint = {
        "manifest_sha256": _digest(manifest),
        "fixture_sha256": _digest(fixture),
        "parser_version": version("pypdfium2"),
        "stage": "bm25",
        "k": LIMIT,
    }
    if any(baseline[key] != value for key, value in fingerprint.items()):
        raise ValueError("Phase 9 baseline does not match the benchmark inputs.")
    sources = {source.id: source for source in load_sources(manifest)}
    native = {source.id: load_pages(source) for source in sources.values()}
    pages = {source.sha256: {p["page"]: p["text"] for p in native[source.id]}
             for source in sources.values()}
    passages = {
        source.id: list(page_passages(native[source.id], checksum=source.sha256))
        for source in sources.values()
    }
    questions = _load_questions(fixture, sources, passages)
    fresh = _load_questions(hindi, sources, passages)
    _check_fresh(questions, fresh)
    all_questions = questions + fresh
    indexed = [item for group in passages.values() for item in group]
    hits = [{"id": key, **hit} for key, hit in indexed]
    query_vectors = np.asarray(
        embed_for_search([q["question"] for q in all_questions], query=True), dtype=np.float32,
    )
    vectors = np.concatenate([
        np.asarray(embed_for_search([hit["text"] for hit in batch]), dtype=np.float32)
        for batch in batched(hits, 16)
    ])
    model, dimension = embedding_config()
    if vectors.shape != (len(hits), dimension) or query_vectors.shape != (len(all_questions), dimension):
        raise ValueError("E5 returned unexpected vector dimensions.")
    if not np.isfinite(vectors).all() or not np.isfinite(query_vectors).all():
        raise ValueError("E5 returned a non-finite vector.")
    opensearch_version = opensearch("/")["version"]["number"]
    if opensearch_version != baseline["opensearch_version"]:
        raise ValueError("OpenSearch version differs from the Phase 9 baseline.")
    pilot = [i for i, hit in enumerate(hits) if hit["sha256"] == PUBLIC_CHECKSUM]
    expanded = list(range(len(hits)))
    return {
        **fingerprint,
        "opensearch_version": opensearch_version,
        "baseline_sha256": _digest(baseline_bytes),
        "hindi_fixture_sha256": _digest(hindi),
        "embedding_model": model,
        "runtime": {name: version(name) for name in ("numpy", "onnxruntime", "tokenizers")},
        "candidates": CANDIDATES,
        "rrf_k": RRF_K,
        "pilot_scope": _measure(baseline["pilot_scope"], all_questions, indexed, hits, pages,
                                pilot, query_vectors @ vectors[pilot].T),
        "expanded_scope": _measure(baseline["expanded_scope"], all_questions, indexed, hits, pages,
                                   expanded, query_vectors @ vectors.T, serving_vectors=vectors),
    }


def _measure(baseline, questions, indexed, hits, pages, positions, similarities, *, serving_vectors=None):
    if len(positions) != baseline["passages"]:
        raise ValueError("Passage count differs from the Phase 9 baseline.")
    expected = {row["id"]: row for row in baseline["cases"]}
    selected = [hits[i] for i in positions]
    checksums = sorted({hit["sha256"] for hit in selected})
    rows = []
    with temporary_keyword_index([indexed[i] for i in positions]) as index:
        for question, scores in zip(questions, similarities, strict=True):
            keyword = keyword_search(question["question"], CANDIDATES, index, checksums=checksums)
            dense = _top_dense(selected, scores)
            for hit in keyword + dense:
                if hit["sha256"] not in checksums:
                    raise ValueError("Search returned evidence outside the benchmark scope.")
                verified_passage(hit, pages[hit["sha256"]], checksum=hit["sha256"])
            evidence = question["evidence"]
            ranks = {
                "bm25": score(keyword[:LIMIT], evidence),
                "dense": score(dense[:LIMIT], evidence),
                "hybrid": score(fuse(keyword, dense, LIMIT), evidence),
            }
            prior = expected.pop(question["id"], None)
            if prior is not None and (ranks["bm25"] != prior["ranks"] or evidence != prior["evidence"]):
                raise ValueError(f"Phase 9 evidence or ranking changed for {question['id']}.")
            rows.append({
                "id": question["id"], "group": question["group"], "fresh": prior is None,
                "shared": all(span["sha256"] == PUBLIC_CHECKSUM for span in evidence),
                "ranks": ranks, "evidence": evidence,
            })
    if expected:
        raise ValueError("The benchmark omitted Phase 9 questions.")
    original = [row for row in rows if not row["fresh"]]
    report = {
        "passages": len(positions),
        "overall": _summary(original),
        "shared": _summary([row for row in original if row["shared"]]),
        "diagnostic_hindi": _summary([row for row in original if row["group"] == "cross-language"]),
        "fresh_hindi": _summary([row for row in rows if row["fresh"]]),
        "cases": rows,
    }
    if serving_vectors is not None:
        report["serving"] = _measure_serving(questions, indexed, pages, checksums, serving_vectors)
    return report


def _measure_serving(questions, indexed, pages, checksums, vectors):
    passages = [(key, {**hit, "vector": vector.tolist()})
                for (key, hit), vector in zip(indexed, vectors, strict=True)]
    with temporary_keyword_index(passages, dimension=vectors.shape[1]) as index:
        return {stage: _time_stage(questions, stage, index, checksums, pages)
                for stage in ("bm25", "hybrid")}


def _time_stage(questions, stage, index, checksums, pages):
    with (
        ThreadPoolExecutor(max_workers=SEARCH_CONCURRENCY) as requests,
        ThreadPoolExecutor(max_workers=SEARCH_CONCURRENCY) as vectors,
    ):
        def measure(question):
            start = perf_counter()
            hits = _served_hits(question["question"], stage, index, checksums, pages, vectors)
            return perf_counter() - start, score(hits, question["evidence"])

        list(requests.map(measure, questions[:SEARCH_CONCURRENCY]))
        times, ranks = zip(*requests.map(measure, questions), strict=True)
    return {
        "concurrency": SEARCH_CONCURRENCY,
        "requests": len(times),
        "p95_seconds": round(sorted(times)[ceil(0.95 * len(times)) - 1], 4),
        "ranks": dict(zip((q["id"] for q in questions), ranks, strict=True)),
    }


def _served_hits(query, stage, index, checksums, pages, worker):
    dense = (worker.submit(dense_search, query, CANDIDATES, index, checksums=checksums)
             if stage == "hybrid" else None)
    keyword = keyword_search(query, CANDIDATES if dense else LIMIT, index, checksums=checksums)
    vector_hits = dense.result() if dense else []
    for hit in keyword + vector_hits:
        if hit["sha256"] not in checksums:
            raise ValueError("Search returned evidence outside the benchmark scope.")
        verified_passage(hit, pages[hit["sha256"]], checksum=hit["sha256"])
    return fuse(keyword, vector_hits, LIMIT) if dense else keyword


def _top_dense(hits, scores):
    order = sorted(
        range(len(hits)),
        key=lambda i: (-float(scores[i]), hits[i]["page"], hits[i]["start"], hits[i]["sha256"]),
    )
    return [hits[i] for i in order[:CANDIDATES]]


def _check_fresh(original, fresh):
    ids = {q["id"] for q in original}
    prompts = {" ".join(q["question"].casefold().split()) for q in original}
    for question in fresh:
        prompt = " ".join(question["question"].casefold().split())
        if question["id"] in ids or prompt in prompts or question["group"] != "cross-language":
            raise ValueError(f"Invalid fresh Hindi question {question['id']}.")


def _summary(rows):
    return {stage: _metrics([{"ranks": row["ranks"][stage]} for row in rows]) for stage in STAGES}


def _digest(data):
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Verified Phase 9 benchmark report")
    print(json.dumps(evaluate(parser.parse_args().baseline), indent=2))
