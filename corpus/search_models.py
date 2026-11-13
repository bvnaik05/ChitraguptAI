import os
from math import isfinite

from corpus.local_service import request_json
from corpus.model_runtime import EMBEDDING_MODEL, EMBEDDING_PORT, RERANKER_MODEL, RERANKER_PORT
from corpus.search_terms import expand_query


EMBEDDING_DIMENSION = 1024
QUERY_INSTRUCTION = "Instruct: Retrieve passages from Indian higher education policy that answer the question.\nQuery: "


def embedding_config():
    if os.environ.get("CHITRAGUPT_E5_BASE_DIR"):
        from corpus.onnx_search import E5_BASE_MODEL

        return E5_BASE_MODEL, 768
    if os.environ.get("CHITRAGUPT_E5_DIR"):
        from corpus.onnx_search import E5_MODEL

        return E5_MODEL, 384
    return EMBEDDING_MODEL, EMBEDDING_DIMENSION


def embed_for_search(texts, *, query=False):
    if query:
        texts = [expand_query(text) for text in texts]
    directory = os.environ.get("CHITRAGUPT_E5_BASE_DIR") or os.environ.get("CHITRAGUPT_E5_DIR")
    if directory:
        from corpus.onnx_search import vectors

        prefix = "query: " if query else "passage: "
        model, _ = embedding_config()
        return vectors(directory, [prefix + text for text in texts], model=model)
    if query:
        return embed([QUERY_INSTRUCTION + text for text in texts])
    return embed(texts, timeout=240)


def reranker_model():
    if os.environ.get("CHITRAGUPT_MINILM_DIR"):
        from corpus.onnx_search import MINILM_MODEL

        return MINILM_MODEL
    return RERANKER_MODEL


def embed(texts, timeout=30):
    response = request_json(EMBEDDING_PORT, "/v1/embeddings", "POST", {
        "model": EMBEDDING_MODEL,
        "input": texts,
    }, timeout=timeout)
    try:
        if response["model"] != EMBEDDING_MODEL:
            raise ValueError("Unexpected embedding model.")
        items = sorted(response["data"], key=lambda item: item["index"])
        if [item["index"] for item in items] != list(range(len(texts))):
            raise ValueError("Expected an embedding for each input.")
        vectors = [item["embedding"] for item in items]
        for vector in vectors:
            if (
                len(vector) != EMBEDDING_DIMENSION
                or not all(isfinite(value) for value in vector)
                or not any(vector)
            ):
                raise ValueError("Invalid embedding vector.")
        return vectors
    except (KeyError, TypeError, ValueError) as error:
        raise OSError("The embedding service returned invalid vectors.") from error


def rerank(query, passages):
    if not passages:
        return []
    query = expand_query(query)
    texts = [passage["text"] for passage in passages]
    directory = os.environ.get("CHITRAGUPT_MINILM_DIR")
    if directory:
        from corpus.onnx_search import scores

        ranking = [{"index": i, "relevance_score": score} for i, score in enumerate(scores(directory, query, texts))]
        return _rank(passages, ranking)
    response = request_json(RERANKER_PORT, "/v1/rerank", "POST", {
        "model": RERANKER_MODEL,
        "query": query,
        "documents": texts,
    }, timeout=90)
    try:
        if response["model"] != RERANKER_MODEL:
            raise ValueError("Unexpected reranking model.")
        return _rank(passages, response["results"])
    except (KeyError, TypeError, ValueError) as error:
        raise OSError("The reranking service returned invalid scores.") from error


def _rank(passages, scores):
    if sorted(item["index"] for item in scores) != list(range(len(passages))):
        raise OSError("Expected one reranking score for each passage.")
    if not all(isfinite(item["relevance_score"]) for item in scores):
        raise OSError("Invalid reranking score.")
    order = sorted(scores, key=lambda item: (-item["relevance_score"], item["index"]))
    return [passages[item["index"]] for item in order]
