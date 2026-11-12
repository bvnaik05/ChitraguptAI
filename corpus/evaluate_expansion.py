import argparse
import json
from hashlib import sha256
from importlib.metadata import version
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from corpus.evaluate_search import LIMIT, matches, retrieval_metrics, score
from corpus.evidence import verified_passage
from corpus.expansion_corpus import MANIFEST, load_pages, load_sources, page_coverage
from corpus.search import PUBLIC_CHECKSUM
from corpus.search_index import keyword_search, opensearch, page_passages, temporary_keyword_index


FIXTURE = MANIFEST.with_name("expansion-queries.json")


class EvidenceLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    page: int = Field(ge=1, strict=True)
    terms: list[str] = Field(min_length=1)


class ExpansionQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")
    group: Literal["identifier", "paraphrase", "cross-language", "numeric", "version", "multi-source", "table"]
    question: str = Field(min_length=1, max_length=240, pattern=r"\S")
    evidence: list[EvidenceLabel] = Field(min_length=1)


def evaluate(*, labels_only=False):
    manifest, fixture = MANIFEST.read_bytes(), FIXTURE.read_bytes()
    sources = {source.id: source for source in load_sources(manifest)}
    pages = {source.id: load_pages(source) for source in sources.values()}
    passages = {source.id: list(page_passages(pages[source.id], checksum=source.sha256))
                for source in sources.values()}
    questions = _load_questions(fixture, sources, passages)
    baseline_id = next(source.id for source in sources.values() if source.sha256 == PUBLIC_CHECKSUM)
    if not any(all(span["sha256"] == PUBLIC_CHECKSUM for span in case["evidence"]) for case in questions):
        raise ValueError("The evaluation needs questions shared by both corpora.")
    report = {
        "manifest_sha256": sha256(manifest).hexdigest(), "fixture_sha256": sha256(fixture).hexdigest(),
        "parser_version": version("pypdfium2"), "stage": "bm25", "k": LIMIT,
        "sources": [page_coverage(source, pages[source.id]) for source in sources.values()],
        "questions": len(questions),
    }
    if labels_only:
        return report
    return {
        **report, "opensearch_version": opensearch("/")["version"]["number"],
        "pilot_scope": _measure(questions, [sources[baseline_id]], pages, passages),
        "expanded_scope": _measure(questions, list(sources.values()), pages, passages),
    }


def _load_questions(fixture, sources, passages):
    cases = [ExpansionQuestion.model_validate(item) for item in json.loads(fixture)]
    prompts = {" ".join(case.question.casefold().split()) for case in cases}
    if not cases or len({case.id for case in cases}) != len(cases) or len(prompts) != len(cases):
        raise ValueError("The evaluation needs distinct question IDs and prompts.")

    questions = []
    for case in cases:
        evidence = []
        label_keys = {(label.source, label.page, tuple(sorted(label.terms))) for label in case.evidence}
        if len(label_keys) != len(case.evidence):
            raise ValueError(f"{case.id} has duplicate evidence labels.")
        for label in case.evidence:
            if label.source not in sources or any(not term.strip() for term in label.terms):
                raise ValueError(f"{case.id} has an invalid source or evidence term.")
            source = sources[label.source]
            span = {"sha256": source.sha256, "page": label.page, "terms": label.terms}
            if not any(matches(hit, span) for _, hit in passages[label.source]):
                raise ValueError(f"{case.id} has no matching passage on {source.id} page {label.page}.")
            evidence.append({**span, "source": source.id, "source_url": f"{source.url}#page={label.page}"})
        questions.append({"id": case.id, "question": case.question, "group": case.group,
                          "family": sources[case.evidence[0].source].family, "evidence": evidence})
    return questions


def _measure(questions, sources, pages, passages):
    indexed = [passage for source in sources for passage in passages[source.id]]
    by_checksum = {source.sha256: {page["page"]: page["text"] for page in pages[source.id]} for source in sources}
    with temporary_keyword_index(indexed) as index:
        rows = [_run_question(case, index, by_checksum) for case in questions]
    return {
        "documents": len(sources), "passages": len(indexed), "overall": _metrics(rows),
        "pilot_questions": _metrics([row for row in rows if row["pilot_question"]]),
        "by_family": _by(rows, "family"), "by_group": _by(rows, "group"), "cases": rows,
    }


def _run_question(case, index, by_checksum):
    hits = keyword_search(case["question"], LIMIT, index, checksums=list(by_checksum))
    for hit in hits:
        checksum = hit.get("sha256")
        if not isinstance(checksum, str) or checksum not in by_checksum:
            raise OSError("Benchmark search returned a source outside the selected corpus.")
        verified_passage(hit, by_checksum[checksum], checksum=checksum)
    return {"id": case["id"], "group": case["group"], "family": case["family"],
            "pilot_question": all(span["sha256"] == PUBLIC_CHECKSUM for span in case["evidence"]),
            "ranks": score(hits, case["evidence"]), "evidence": case["evidence"]}


def _by(rows, field):
    return {value: _metrics([row for row in rows if row[field] == value])
            for value in sorted({row[field] for row in rows})}


def _metrics(rows):
    ranks = [row["ranks"] for row in rows]
    return {"questions": len(rows), "complete_questions": sum(None not in row for row in ranks),
            **retrieval_metrics(ranks)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare verified BM25 evidence across the pilot and expanded corpora.")
    parser.add_argument("--labels-only", action="store_true", help="Verify sources and labels without OpenSearch.")
    print(json.dumps(evaluate(labels_only=parser.parse_args().labels_only), indent=2))
