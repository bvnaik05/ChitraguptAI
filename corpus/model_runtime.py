import argparse
import os
from hashlib import file_digest
from pathlib import Path


EMBEDDING_MODEL = "qwen3-embedding-0.6b-q8@370f27d7550e0def9b39c1f16d3fbaa13aa67728"
EMBEDDING_PORT = 8081
RERANKER_MODEL = "qwen3-reranker-0.6b-q8@a02f48bb4f057028298c21fa033da2b30d7742d5"
RERANKER_PORT = 8082
GENERATOR_MODEL = "qwen3-0.6b-q8@23749fefcc72300e3a2ad315e1317431b06b590a"
GENERATOR_PORT = 8083

MODELS = {
    "embedding": (
        EMBEDDING_MODEL,
        EMBEDDING_PORT,
        "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439",
        ["--embedding", "--pooling", "last"],
    ),
    "reranker": (
        RERANKER_MODEL,
        RERANKER_PORT,
        "22c9979ce4fbcdc5acdc310c6641c32797eff1aa980b8f7a2db8a8ea23429a48",
        ["--embedding", "--reranking", "--pooling", "rank"],
    ),
    "generator": (
        GENERATOR_MODEL,
        GENERATOR_PORT,
        "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",
        ["--no-warmup", "--reasoning", "off"],
    ),
}


def serve(kind, server, weights):
    model, port, checksum, options = MODELS[kind]
    with weights.open("rb") as model_file:
        if file_digest(model_file, "sha256").hexdigest() != checksum:
            raise ValueError(f"Weights do not match {model}.")
    command = [
        str(server.resolve()), "-m", str(weights.resolve()),
        "--host", "127.0.0.1", "--port", str(port), "--alias", model, "--no-ui",
        "--threads", "2", "--threads-batch", "4", "--parallel", "1",
        "--ctx-size", "4096", "--batch-size", "2048", "--ubatch-size", "2048",
        *options,
    ]
    os.execv(command[0], command)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve pinned GGUF weights with local llama.cpp.")
    parser.add_argument("kind", choices=MODELS)
    parser.add_argument("server", type=Path)
    parser.add_argument("weights", type=Path)
    arguments = parser.parse_args()
    serve(arguments.kind, arguments.server, arguments.weights)
