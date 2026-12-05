"""CPU inference for the pinned MiniLM export included in the deployment image."""

from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


class MiniLMOnnxEmbedder:
    dimension = 384
    batch_size = 8

    def __init__(self, directory: Path):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(
            directory / "model.onnx", sess_options=options, providers=["CPUExecutionProvider"]
        )
        self._tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self._tokenizer.enable_truncation(max_length=256)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

    def embed(self, texts: list[str]) -> list[list[float]]:
        results = []
        for start in range(0, len(texts), self.batch_size):
            batch = self._tokenizer.encode_batch(texts[start:start + self.batch_size])
            mask = np.asarray([entry.attention_mask for entry in batch], dtype=np.int64)
            tokens = self._session.run(None, {
                "input_ids": np.asarray([entry.ids for entry in batch], dtype=np.int64),
                "attention_mask": mask,
                "token_type_ids": np.asarray([entry.type_ids for entry in batch], dtype=np.int64),
            })[0]
            expanded_mask = mask[:, :, None].astype(tokens.dtype)
            pooled = (tokens * expanded_mask).sum(axis=1) / expanded_mask.sum(axis=1)
            pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
            results.extend(pooled.tolist())
        return results
