"""L3 reranking: a cross-encoder reorders the vector arm's top 50, scored on the frozen labels.

    python -m eval.retrieval.run_rerank   # downloads the reranker once (~80 MB); writes rerank.json

No database: the vector arm (exact cosine scan, ties by chunk ID, exact control-ID
matches first) is reproduced in numpy from the committed vectors and must match the
pgvector scores in baseline.json, which rerank.json is compared against. The model
is ms-marco-MiniLM-L6-v2 (ONNX via fastembed, no torch), pinned like the embedder;
it reads at most 512 tokens per pair, so long scenario queries are truncated.
Pool recall is the share of relevant controls anywhere in the candidates, the
ceiling no reranker can exceed.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

import numpy as np

from eval.metrics.retrieval import bootstrap_ci, collapse_to_controls, score_queries
from eval.retrieval.run_l3 import BASELINE, CORPUS, HERE, K, METRICS, load_queries, load_query_vectors, scorable, summarize
from rag.embed import passage_text, verify_model_file
from rag.query import control_ids_in

OUT = HERE / "rerank.json"
CANDIDATES = 50  # same pool size the store's hybrid arm takes from each arm
MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"  # ONNX export of cross-encoder/ms-marco-MiniLM-L6-v2
REVISION = "a09144355adeed5f58c8ed011d209bf8ee5a1fec"
MODEL_FILE = "onnx/model.onnx"
MODEL_SHA256 = "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870"


def cross_encoder():
    """Returns score(query, passages) -> list of floats, in passage order."""
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or str(Path(tempfile.gettempdir()) / "fastembed_cache")
    model = TextCrossEncoder(MODEL, cache_dir=cache_dir)
    verify_model_file(Path(cache_dir), MODEL, REVISION, MODEL_FILE, MODEL_SHA256)
    return lambda query, passages: [float(s) for s in model.rerank(query, passages, batch_size=16)]


def load_corpus() -> tuple[list[dict], np.ndarray]:
    lines = (CORPUS / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()], np.load(CORPUS / "embeddings.npy")


def candidates(query: str, query_vec: np.ndarray, chunks: list[dict], vectors: np.ndarray) -> tuple[list[str], list[str]]:
    """(exact control-ID matches in query order, the rest of the top CANDIDATES by cosine similarity)."""
    ids = control_ids_in(query)
    exact = [c["chunk_id"] for c in sorted((c for c in chunks if c["control_id"] in ids),
                                           key=lambda c: (ids.index(c["control_id"]), c["chunk_id"]))]
    sims = vectors @ np.asarray(query_vec, dtype=np.float32)
    top = sorted(range(len(chunks)), key=lambda i: (-sims[i], chunks[i]["chunk_id"]))[:CANDIDATES]
    return exact, [chunks[i]["chunk_id"] for i in top if chunks[i]["chunk_id"] not in exact]


def rank(queries, qvecs, chunks, vectors, score=None) -> dict:
    """Per query: the vector top-K, the reranked top-K (if `score` is given), and the full pool."""
    by_id = {c["chunk_id"]: c for c in chunks}
    out = {"vector": {}, "rerank": {}, "pool": {}, "ms": []}
    for q, v in zip(queries, qvecs):
        exact, rest = candidates(q["text"], v, chunks, vectors)
        out["vector"][q["id"]] = (exact + rest)[:K]
        out["pool"][q["id"]] = exact + rest
        if score:
            start = time.perf_counter()
            scores = score(q["text"], [passage_text(by_id[c]) for c in rest])
            out["ms"].append((time.perf_counter() - start) * 1000)
            reordered = [c for _, c in sorted(zip(scores, rest), key=lambda sc: (-sc[0], sc[1]))]
            out["rerank"][q["id"]] = (exact + reordered)[:K]
    return out


def main() -> int:
    all_queries = load_queries()
    queries, qvecs, unscored = scorable(all_queries, load_query_vectors(all_queries))
    qrels = {q["id"]: q["relevant"] for q in queries}
    group_of = {q["id"]: q["group"] for q in queries}
    ranked = rank(queries, qvecs, *load_corpus(), score=cross_encoder())

    base = json.loads(BASELINE.read_text(encoding="utf-8"))["arms"]["vector"]["per_query"]
    vector = score_queries(ranked["vector"], qrels)
    if drift := sorted(q for q in vector if any(abs(vector[q][m] - base[q][m]) > 1e-9 for m in METRICS)):
        print(f"numpy vector arm disagrees with the pgvector baseline on {drift}", file=sys.stderr)
        return 1

    reranked = score_queries(ranked["rerank"], qrels)
    pool = {q: {"pool_recall": len(set(collapse_to_controls(ranked["pool"][q])) & rel) / len(rel)}
            for q, rel in qrels.items()}
    result = {
        "k": K, "candidates": CANDIDATES, "queries": len(queries), "unscored": unscored,
        "reranker": {"model": MODEL, "revision": REVISION},
        "vector_rerank": {"per_query": reranked, **summarize(reranked, group_of)},
        "paired_change_vs_vector": {
            m: [round(x, 4) for x in bootstrap_ci({q: reranked[q][m] - base[q][m] for q in base if q in qrels}, seed=0)]
            for m in METRICS},
        "pool_recall": summarize(pool, group_of, ("pool_recall",))["summary"],
    }
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("paired_change_vs_vector", "pool_recall")}, indent=1))
    # Wall-clock on this machine: printed, not written, so rerank.json stays reproducible.
    print(f"rerank median latency: {median(ranked['ms']):.0f} ms per query")
    return 0


if __name__ == "__main__":
    sys.exit(main())
