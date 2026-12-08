"""Optional cross-encoder reranking of retrieved candidates (off unless asked for).

ms-marco-MiniLM-L6-v2 through fastembed (ONNX, already a retrieval dependency, no
torch), pinned and hash-checked like the embedder. Shared by the runtime retriever
(`default_retriever(rerank=True)` or PD_RERANK=1) and eval.retrieval.run_rerank.
The model reads at most 512 tokens per pair, so long queries are truncated.
"""

from __future__ import annotations

import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Callable

MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"  # ONNX export of cross-encoder/ms-marco-MiniLM-L6-v2
REVISION = "a09144355adeed5f58c8ed011d209bf8ee5a1fec"
MODEL_FILE = "onnx/model.onnx"
MODEL_SHA256 = "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870"

Scorer = Callable[[str, list[str]], list[float]]


@lru_cache(maxsize=1)
def cross_encoder() -> Scorer:
    """Returns score(query, passages) -> list of floats, in passage order. Loaded once per process."""
    from fastembed.rerank.cross_encoder import TextCrossEncoder  # lazy: only when reranking is on

    from rag.embed import verify_model_file

    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or str(Path(tempfile.gettempdir()) / "fastembed_cache")
    model = TextCrossEncoder(MODEL, cache_dir=cache_dir)
    verify_model_file(Path(cache_dir), MODEL, REVISION, MODEL_FILE, MODEL_SHA256)
    return lambda query, passages: [float(s) for s in model.rerank(query, passages, batch_size=16)]


def rerank(query: str, ids: list[str], texts: list[str], score: Scorer) -> list[str]:
    """`ids` reordered by cross-encoder score, highest first; ties by ID."""
    if not ids:
        return []
    scores = score(query, texts)
    return [i for _, i in sorted(zip(scores, ids), key=lambda si: (-si[0], si[1]))]
