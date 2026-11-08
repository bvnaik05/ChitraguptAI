import json
from hashlib import sha256
from uuid import uuid4

from corpus.catalog import artifact_directory, connect
from corpus.local_service import request_json
from corpus.search import PUBLIC_CHECKSUM, page_url, public_native_run


INDEX = "chitragupt-public"
MAPPING = {
    "sha256": {"type": "keyword"},
    "page": {"type": "integer"},
    "start": {"type": "integer", "index": False},
    "end": {"type": "integer", "index": False},
    "text": {"type": "text"},
}


def keyword_search(query, limit):
    response = opensearch(f"/{INDEX}/_search?allow_partial_search_results=false", "POST", {
        "size": limit,
        "sort": ["_score", "page", "start"],
        "timeout": "5s",
        "query": {"bool": {
            "filter": [{"term": {"sha256": PUBLIC_CHECKSUM}}],
            "must": [{"match": {"text": query}}],
        }},
    })
    if response["timed_out"]:
        raise TimeoutError("Keyword search timed out.")
    return [
        {"id": hit["_id"], **hit["_source"], "page_url": page_url(hit["_source"]["page"])}
        for hit in response["hits"]["hits"]
    ]


def rebuild():
    with connect() as connection:
        run = public_native_run(connection)
    if run is None:
        raise ValueError("Extract native text from the public source before indexing.")

    path = artifact_directory(PUBLIC_CHECKSUM) / f"{run['id']}.json"
    data = path.read_bytes()
    passages = list(page_passages(json.loads(data)["pages"]))
    if not passages:
        raise ValueError("The public extraction has no searchable text.")

    index = f"{INDEX}-{uuid4().hex}"
    opensearch(f"/{index}", "PUT", {
        "settings": {"number_of_shards": 1, "number_of_replicas": 0},
        "mappings": {
            "dynamic": "strict",
            "properties": MAPPING,
            "_meta": {"parser_version": run["parser_version"], "extraction_sha256": sha256(data).hexdigest()},
        },
    })
    lines = []
    for hit_id, passage in passages:
        lines.extend(({"index": {"_id": hit_id}}, passage))
    bulk = "".join(json.dumps(line) + "\n" for line in lines).encode()
    if opensearch(f"/{index}/_bulk?refresh=true", "POST", bulk)["errors"]:
        raise OSError("Some passages failed to index. The search alias was left in place.")
    opensearch("/_aliases", "POST", {"actions": [
        {"remove": {"index": f"{INDEX}-*", "alias": INDEX, "must_exist": False}},
        {"add": {"index": index, "alias": INDEX}},
    ]})
    return index, len(passages)


def page_passages(pages):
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
                digest = sha256(passage.encode()).hexdigest()[:16]
                yield f"{PUBLIC_CHECKSUM}:{page['page']}:{start}:{end}:{digest}", {
                    "sha256": PUBLIC_CHECKSUM, "page": page["page"],
                    "start": start, "end": end, "text": passage,
                }
            if end == len(text):
                break
            start = end - 200


def opensearch(path, method="GET", body=None):
    return request_json(9200, path, method, body)


if __name__ == "__main__":
    name, count = rebuild()
    print(f"Indexed {count} public passages in {name}")
