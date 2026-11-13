import argparse
import json
import os
from contextlib import contextmanager
from hashlib import sha256
from itertools import batched
from uuid import uuid4

from corpus.catalog import connect
from corpus.extract import read_native_snapshot
from corpus.local_service import LocalServiceHTTPError, request_json
from corpus.search import PUBLIC_CHECKSUM, public_native_run
from corpus.search_models import embed_for_search, embedding_config
from corpus.search_terms import policy_terms


INDEX = "chitragupt-public"
INDEX_SETTINGS = {"number_of_shards": 1, "number_of_replicas": 0}
PUBLIC_FILTER = {"term": {"sha256": PUBLIC_CHECKSUM}}
MAPPING = {
    "sha256": {"type": "keyword"},
    "page": {"type": "integer"},
    "start": {"type": "integer", "index": False},
    "end": {"type": "integer", "index": False},
    "text": {"type": "text"},
}


def keyword_search(query, limit, index=INDEX, *, checksums=None):
    terms = policy_terms(query)
    source_filter = PUBLIC_FILTER if checksums is None else {"terms": {"sha256": checksums}}
    return _search(index, limit, {"bool": {
        "filter": [source_filter],
        "must": [{"match": {"text": " ".join((query, *terms))}}],
        "should": [{"match_phrase": {"text": {"query": term, "boost": 3}}} for term in terms],
    }})


def dense_search(query, limit, index=None, *, checksums=None):
    if index is None:
        index, _ = dense_snapshot()
    vector, = embed_for_search([query], query=True)
    return _search(index, limit, {"script_score": {
        "query": PUBLIC_FILTER if checksums is None else {"terms": {"sha256": checksums}},
        "script": {
            "lang": "knn",
            "source": "knn_score",
            "params": {"field": "vector", "query_value": vector, "space_type": "cosinesimil"},
        },
    }})


@contextmanager
def temporary_keyword_index(passages, *, dimension=None):
    index = f"chitragupt-benchmark-{uuid4().hex}"
    fields = dict(MAPPING)
    if dimension is not None:
        fields["vector"] = {"type": "knn_vector", "dimension": dimension}
    try:
        created = opensearch(f"/{index}", "PUT", {
            "settings": INDEX_SETTINGS,
            "mappings": {"dynamic": "strict", "properties": fields},
        }, timeout=90)
        if created.get("acknowledged") is not True:
            raise OSError("Benchmark index creation was not acknowledged.")
        for batch in batched(passages, 128):
            _index_passages(index, batch)
        opensearch(f"/{index}/_refresh", "POST", timeout=90)
        if opensearch(f"/{index}/_count")["count"] != len(passages):
            raise OSError("The benchmark index has a different passage count.")
        yield index
    finally:
        try:
            opensearch(f"/{index}", "DELETE")
        except LocalServiceHTTPError as error:
            if error.status != 404:
                raise


def active_snapshot():
    mappings = opensearch(f"/{INDEX}/_mapping")
    try:
        if len(mappings) != 1:
            raise ValueError("Expected one active public search index.")
        index, mapping = next(iter(mappings.items()))
        metadata = mapping["mappings"].get("_meta", {})
        if not isinstance(metadata, dict):
            raise ValueError("Expected an index metadata object.")
        return index, metadata
    except (AttributeError, TypeError, KeyError, ValueError) as error:
        raise OSError("The active public index has invalid metadata.") from error


def dense_snapshot():
    index, metadata = active_snapshot()
    if metadata.get("embedding_model") != embedding_config()[0]:
        raise OSError("Rebuild the search index with the selected embedding model.")
    return index, metadata


def _search(index, limit, query):
    response = opensearch(f"/{index}/_search?allow_partial_search_results=false", "POST", {
        "size": limit,
        "sort": ["_score", "page", "start", "sha256"],
        "timeout": "5s",
        "_source": list(MAPPING),
        "query": query,
    })
    try:
        if response["timed_out"]:
            raise TimeoutError("Passage search timed out.")
        return [
            {"id": hit["_id"], **hit["_source"]}
            for hit in response["hits"]["hits"]
        ]
    except (KeyError, TypeError) as error:
        raise OSError("The search index returned invalid passages.") from error


def rebuild(with_vectors=False):
    with connect() as connection:
        connection.autocommit = True
        locked = connection.execute("SELECT pg_try_advisory_lock(4981035) AS acquired").fetchone()
        if not locked["acquired"]:
            raise OSError("A public search rebuild is already running.")
        return _rebuild(connection, with_vectors)


def _rebuild(connection, with_vectors):
    run = public_native_run(connection)
    if run is None:
        raise ValueError("Extract native text from the public source before indexing.")

    data, pages = read_native_snapshot(run)
    passages = list(page_passages(pages))
    if not passages:
        raise ValueError("The public extraction has no searchable text.")

    fields = MAPPING.copy()
    metadata = {"parser_version": run["parser_version"], "extraction_sha256": sha256(data).hexdigest()}
    if with_vectors:
        model, dimension = embedding_config()
        fields["vector"] = {"type": "knn_vector", "dimension": dimension}
        metadata["embedding_model"] = model
    mapping = {"dynamic": "strict", "properties": fields, "_meta": metadata}
    fingerprint = json.dumps([mapping, [hit_id for hit_id, _ in passages]], sort_keys=True).encode()
    index = f"{INDEX}-{sha256(fingerprint).hexdigest()[:24]}"
    # Identical extraction bytes can reuse the same passages and vectors.
    metadata["extraction_id"] = str(run["id"])
    _create_index(index, mapping)

    if with_vectors:
        indexed = opensearch(f"/{index}/_mget?_source=false", "POST", {
            "ids": [hit_id for hit_id, _ in passages],
        }, timeout=90)
        existing = {doc["_id"] for doc in indexed["docs"] if doc.get("found")}
        remaining = [row for row in passages if row[0] not in existing]
        for batch in batched(remaining, 4):
            vectors = embed_for_search([passage["text"] for _, passage in batch])
            for (_, passage), vector in zip(batch, vectors, strict=True):
                passage["vector"] = vector
            _index_passages(index, batch)
    else:
        _index_passages(index, passages)
    opensearch(f"/{index}/_refresh", "POST", timeout=90)
    latest = public_native_run(connection)
    if latest is None or latest["id"] != run["id"]:
        raise OSError("A newer extraction is ready. The search alias was left in place.")
    _publish(index)
    return index, len(passages)


def _publish(index):
    actions = []
    try:
        current, _ = active_snapshot()
    except LocalServiceHTTPError as error:
        if error.status != 404:
            raise
    else:
        if current == index:
            return
        actions.append({"remove": {"index": current, "alias": INDEX, "must_exist": True}})
    actions.append({"add": {"index": index, "alias": INDEX}})
    result = opensearch("/_aliases", "POST", {"actions": actions}, timeout=90)
    if result.get("acknowledged") is not True:
        raise OSError("Search index publication was not acknowledged.")


def _create_index(index, mapping):
    try:
        current = opensearch(f"/{index}/_mapping", timeout=90)[index]["mappings"].get("_meta", {})
    except LocalServiceHTTPError as error:
        if error.status != 404:
            raise
        opensearch(f"/{index}", "PUT", {
            "settings": INDEX_SETTINGS,
            "mappings": mapping,
        }, timeout=90)
    else:
        target = mapping["_meta"]
        if any(current.get(key) != value for key, value in target.items() if key != "extraction_id"):
            raise OSError("The existing search index has unexpected snapshot metadata.")
        if current.get("extraction_id") != target["extraction_id"]:
            opensearch(f"/{index}/_mapping", "PUT", {"_meta": target}, timeout=90)


def _index_passages(index, passages):
    lines = []
    for hit_id, passage in passages:
        lines.extend(({"index": {"_id": hit_id}}, passage))
    bulk = "".join(json.dumps(line) + "\n" for line in lines).encode()
    if opensearch(f"/{index}/_bulk", "POST", bulk, timeout=90)["errors"]:
        raise OSError("Some passages failed to index. The search alias was left in place.")


def passage_id(page, start, end, text, *, checksum=PUBLIC_CHECKSUM):
    digest = sha256(text.encode()).hexdigest()[:16]
    return f"{checksum}:{page}:{start}:{end}:{digest}"


def page_passages(pages, *, checksum=PUBLIC_CHECKSUM):
    for page in pages:
        text = page["text"]
        start = 0
        while start < len(text):
            end = min(start + 1200, len(text))
            if end < len(text):
                boundary = max(text.rfind(" ", end - 200, end), text.rfind("\n", end - 200, end))
                if boundary != -1:
                    end = boundary
            passage = text[start:end]
            if passage.strip():
                yield passage_id(page["page"], start, end, passage, checksum=checksum), {
                    "sha256": checksum, "page": page["page"],
                    "start": start, "end": end, "text": passage,
                }
            if end == len(text):
                break
            start = end - 200


def opensearch(path, method="GET", body=None, timeout=20):
    host = os.environ.get("CHITRAGUPT_SEARCH_HOST", "127.0.0.1")
    return request_json(9200, path, method, body, timeout=timeout, host=host)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild the public search index from native evidence.")
    parser.add_argument("--dense", action="store_true", help="Add embeddings to the index.")
    name, count = rebuild(parser.parse_args().dense)
    print(f"Indexed {count} public passages in {name}")
