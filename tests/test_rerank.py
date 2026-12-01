"""Offline tests for the rerank eval: the numpy vector arm reproduces the committed
pgvector baseline, reranking reorders only the non-exact candidates, and the model
pin is enforced. No model download, no database."""

import hashlib
import json

import pytest

# The default CI job installs no retrieval deps; skip the module instead of failing collection.
np = pytest.importorskip("numpy")

from eval.metrics.retrieval import score_queries  # noqa: E402
from eval.retrieval.run_l3 import BASELINE, load_queries, load_query_vectors, scorable  # noqa: E402
from eval.retrieval.run_rerank import MODEL, MODEL_FILE, MODEL_SHA256, REVISION, load_corpus, rank  # noqa: E402


@pytest.fixture(scope="module")
def labeled():
    all_queries = load_queries()
    queries, qvecs, _ = scorable(all_queries, load_query_vectors(all_queries))
    return queries, qvecs, *load_corpus()


def test_numpy_vector_arm_matches_committed_pgvector_baseline(labeled):
    queries, qvecs, chunks, vectors = labeled
    scores = score_queries(rank(queries, qvecs, chunks, vectors)["vector"], {q["id"]: q["relevant"] for q in queries})
    committed = json.loads(BASELINE.read_text(encoding="utf-8"))["arms"]["vector"]["per_query"]
    for qid, row in scores.items():
        assert row == pytest.approx(committed[qid]), qid


def test_reversed_scores_reverse_only_the_non_exact_candidates(labeled):
    queries, qvecs, chunks, vectors = labeled
    exact_query = next(i for i, q in enumerate(queries) if q["group"] == "exact")
    sl = slice(exact_query, exact_query + 1)
    ranked = rank(queries[sl], qvecs[sl], chunks, vectors, score=lambda q, ps: [float(i) for i in range(len(ps))])
    qid = queries[exact_query]["id"]
    pool, reranked = ranked["pool"][qid], ranked["rerank"][qid]
    n_exact = next(i for i, (a, b) in enumerate(zip(pool, reranked)) if a != b)
    assert n_exact > 0, "exact control-ID matches should stay pinned first"
    assert reranked[n_exact:] == pool[n_exact:][::-1][: len(reranked) - n_exact]


def test_reranker_model_file_must_match_the_pinned_hash(tmp_path):
    from rag.embed import verify_model_file

    path = tmp_path / f"models--{MODEL.replace('/', '--')}" / "snapshots" / REVISION / MODEL_FILE
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not the pinned model")
    with pytest.raises(RuntimeError, match="hash mismatch"):
        verify_model_file(tmp_path, MODEL, REVISION, MODEL_FILE, MODEL_SHA256)


def test_pinned_file_is_rejected_when_another_revision_is_loaded(tmp_path):
    from rag.embed import verify_model_file

    model_dir = tmp_path / f"models--{MODEL.replace('/', '--')}"
    (model_dir / "snapshots" / REVISION / MODEL_FILE).parent.mkdir(parents=True)
    (model_dir / "snapshots" / REVISION / MODEL_FILE).write_bytes(b"pinned")
    (model_dir / "refs").mkdir()
    (model_dir / "refs" / "main").write_text("newer-upstream-revision")
    with pytest.raises(RuntimeError, match="not the pinned"):
        verify_model_file(tmp_path, MODEL, REVISION, MODEL_FILE, hashlib.sha256(b"pinned").hexdigest())
