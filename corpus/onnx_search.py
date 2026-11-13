from functools import lru_cache
from hashlib import file_digest
from pathlib import Path

import numpy as np
from onnxruntime import InferenceSession, SessionOptions
from tokenizers import Tokenizer


E5_MODEL = "multilingual-e5-small-vnni@614241f622f53c4eeff9890bdc4f31cfecc418b3"
E5_BASE_MODEL = "multilingual-e5-base-vnni@ed97393e42a7c4d4fb3309b29b6c66ae9c241205"
MINILM_MODEL = "mmarco-mminilmv2-vnni@1427fd652930e4ba29e8149678df786c240d8825"
CHECKSUMS = {
    E5_BASE_MODEL: (
        "2523551878658b305550d8759443822dbfda9ed9c8012ef2c354ba2c5b9de503",
        "3a56def25aa40facc030ea8b0b87f3688e4b3c39eb8b45d5702b3a1300fe2a20",
    ),
    E5_MODEL: (
        "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
    MINILM_MODEL: (
        "1825907d6c1a9001ff78124780bbde20a614a8c3df3b63409cf3c72c6fe5c8b4",
        "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
    ),
}


def vectors(directory, texts, *, model=E5_MODEL):
    hidden, mask = _run(directory, model, texts)
    pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
    return (pooled / np.linalg.norm(pooled, axis=1, keepdims=True)).tolist()


def scores(directory, query, texts):
    output, _ = _run(directory, MINILM_MODEL, [(query, text) for text in texts])
    return output.reshape(-1).tolist()


def _run(directory, model, inputs):
    try:
        session, tokenizer = _load(directory, model)
        encoded = tokenizer.encode_batch(inputs)
        mask = np.array([item.attention_mask for item in encoded], dtype=np.int64)
        features = {
            "input_ids": np.array([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.array([item.type_ids for item in encoded], dtype=np.int64),
        }
        output, = session.run(None, {item.name: features[item.name] for item in session.get_inputs()})
        return output, mask
    except (RuntimeError, ValueError, KeyError) as error:
        raise OSError(f"Local search inference failed for {model}.") from error


@lru_cache(maxsize=2)
def _load(directory, model):
    weights, tokenizer_path = Path(directory) / "model.onnx", Path(directory) / "tokenizer.json"
    for path, expected in zip((weights, tokenizer_path), CHECKSUMS[model], strict=True):
        with path.open("rb") as source:
            if file_digest(source, "sha256").hexdigest() != expected:
                raise OSError(f"Checksum failed for {path.name} in {model}.")
    options = SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = InferenceSession(str(weights), sess_options=options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    return session, tokenizer
