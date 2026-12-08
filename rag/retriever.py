"""The runtime retriever `--mode rag` calls: query text in, top-k NIST chunks out.

Kept behind a plain callable so the runner can be tested with a stub and no
database or model. The default builds the store from the committed corpus and
embeds queries with the same pinned bge-small model used for the corpus.

Reranking is off by default. With `rerank=True` (or PD_RERANK=1 in the
environment) the hybrid arm's top RERANK_POOL candidates are reordered by the
cross-encoder in rag.rerank; exact control-ID matches stay pinned first, as in
the store. The return shape is unchanged.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable

Retriever = Callable[[str, int], list[dict]]

CORPUS = Path(__file__).resolve().parent / "corpus"
RERANK_POOL = 50  # candidates the cross-encoder reads per query, as in eval.retrieval.run_rerank


def default_retriever(rerank: bool | None = None) -> Retriever:
    """Hybrid search over Postgres + pgvector. Needs PD_PG_DSN and the embedding model (downloaded once).

    `rerank` None means read PD_RERANK ("1" turns it on).
    """
    from rag.embed import FastEmbedBge
    from rag.store import pg

    dsn = os.environ.get("PD_PG_DSN")
    if not dsn:
        raise RuntimeError("--mode rag needs PD_PG_DSN pointing at Postgres with pgvector")
    if rerank is None:
        rerank = os.environ.get("PD_RERANK") == "1"
    conn = pg.connect(dsn)
    pg.load(conn, CORPUS / "chunks.jsonl", CORPUS / "embeddings.npy", CORPUS / "manifest.json")
    chunks = {c["chunk_id"]: c for c in map(json.loads, (CORPUS / "chunks.jsonl").read_text(encoding="utf-8").splitlines()) if c}
    embedder = FastEmbedBge()

    if not rerank:
        def retrieve(query: str, k: int) -> list[dict]:
            ids = pg.search(conn, query, embedder.queries([query])[0], arm="hybrid", k=k)
            return [chunks[i] for i in ids]

        return retrieve

    from rag.embed import passage_text
    from rag.query import control_ids_in
    from rag.rerank import cross_encoder, rerank as reorder

    score = cross_encoder()  # loaded once here, not per query

    def retrieve_reranked(query: str, k: int) -> list[dict]:
        ids = pg.search(conn, query, embedder.queries([query])[0], arm="hybrid", k=max(k, RERANK_POOL))
        wanted = control_ids_in(query)
        exact = [i for i in ids if chunks[i]["control_id"] in wanted]
        rest = [i for i in ids if chunks[i]["control_id"] not in wanted]
        rest = reorder(query, rest, [passage_text(chunks[i]) for i in rest], score)
        return [chunks[i] for i in (exact + rest)[:k]]

    return retrieve_reranked
