# ProgramDynamics: Agentic Project Simulation Engine

A multi-agent simulator that runs proposed software projects through a gated lifecycle review (design, architecture, build, launch readiness) with role-scoped LLM stakeholders playing the four roles that typically gate-keep real engineering programs: a product manager, an engineering lead, a security/privacy reviewer, and a FinOps/legal reviewer. The simulator's purpose is twofold. As a system, it stress-tests project plans by surfacing the concerns a real cross-functional review would raise. As an evaluation target, it provides a structured environment for measuring how well a stochastic multi-agent system can detect known defects, stay in role, and stay grounded under varying prompt and grounding strategies.

The repository includes the simulator itself, a fixed suite of 10 fintech/payments project scenarios with seeded defects, and a four-layer evaluation harness (plus a groundedness stand-in for a planned fifth layer) that produces master tables comparing V1 (baseline), V2 (structured outputs), V3 (tool-calling agents vs. in-prompt context), and V4 (hybrid retrieval over NIST SP 800-53 in Postgres + pgvector, with a cross-encoder rerank comparison and a retrieval-augmented review mode).

## At a Glance

**Stack:** Python, Claude API (structured outputs, tool use), Pydantic, PostgreSQL + pgvector (Neon for the paid trials), fastembed/ONNX embeddings and cross-encoder, pytest, GitHub Actions, Claude Code hooks and permission rules.

| What was built | Measured result |
|----------------|-----------------|
| Multi-agent review with four role-scoped LLM agents running in parallel | 120/120 schema-valid responses, 0 retries (V2); wall time per scenario cut from 92 s to 21 s |
| Eval harness: seeded-defect recall/precision, an LLM judge, paired bootstrap CIs over 3 trials | The judge agreed with 45 human labels at Cohen's κ 0.67; the harness caught a structured-output regression (recall -0.14 vs V1), which was traced to field order and fixed |
| Controlled comparison of tool-calling agents vs in-prompt context | Same recall (1.00) at 75% higher cost for the agents, so in-prompt context was kept |
| RAG over NIST SP 800-53: structure-aware chunks, one Postgres store, vector + full-text search fused with RRF | On paraphrased queries, vector search reached Recall@10 0.52 against 0.26 for full-text; fusion did not beat vector search alone (reported as a null result) |
| Citations constrained by the schema to the chunks actually retrieved | 98% of security-review concerns cite a retrieved control; only 14% of cited controls are relevant, which points to retrieval as the next lever |
| Cross-encoder reranking, off by default (`PD_RERANK=1`) | Offline: no gain over vector search (MRR +0.02 [-0.06, +0.13]) at about 4 s per query on CPU; the paired end-to-end trial is not yet run |

**Engineering practices:**
- Success metrics were fixed before each build.
- Labels are frozen and judged blind, and recorded runs are read-only.
- Model files and the source corpus are pinned and hash-checked.
- CI gates on offline tests and on a Postgres retrieval-regression job.
- Spend is gated: about $0.08 per scenario run, and nothing paid runs without approval.
- Null and negative results are reported as found.

## Baseline Results (V1)

10 scenarios, fintech and payments domain, raw-prompting baseline (no retrieval, no tool-use enforcement). Structural, Functional, and Economics rows are produced by `eval/report.py`; Behavioral rows by `eval/metrics/persona.py`. All numbers committed to this README.

| Pillar | Metric | V1 Baseline |
|--------|--------|-------------|
| Structural | Format pass rate | 100% (40/40 agent responses) |
| Structural | Retries used | 2 |
| Behavioral | In-persona rate (LLM judge, 301 concerns) | 0.73 (per agent: 0.55 to 0.91) |
| Behavioral | Judge-to-human agreement (45 hand-labeled turns) | 0.78 raw, 0.67 Cohen's kappa |
| Functional | Defect-detection recall (tagged) | 0.93 |
| Functional | Defect-detection recall (true, after review) | 1.00 |
| Functional | Defect-detection strict precision (floor) | 0.11 |
| Functional | Unmatched-flag decomposition (judge) | 76% in-persona / 17% partial / 6% drift |
| Economics | Avg cost per scenario (agent runs) | $0.08 |

The two recall numbers report the same underlying behavior at different measurement granularities. Tagged recall is what the scorer produces by matching catalog IDs in concern fields. True recall is what the scorer produces after reviewing the agents' free-text reasoning, which on one scenario identified a seeded defect that the agent recognized but bundled into a related concern instead of tagging separately. The distinction matters because the gap between the two numbers is a tagging-granularity failure, not a detection-capability failure, and the V2 fix for each is different.

Strict precision is reported as a floor, not a truth. It treats every concern that does not match a seeded defect ID as a false positive. The L4 judge decomposes that floor by scope: of the unmatched flags across the suite, 76% were judged in-persona, 17% partially in-role, and 6% persona drift. The judge rates scope, not correctness, so this bounds role drift; it does not establish that the unmatched flags are real catches.

## V2 Results: Structured Outputs

V2 swaps JSON-in-prompt for grammar-constrained structured outputs. The Pydantic schema, narrowed per call to the role, the gate, and the 29-ID defect catalog, compiles into the decoding grammar, so off-catalog defect IDs cannot be emitted. Role reviews run in parallel (sectioning); the deterministic gate rule is unchanged. Each configuration ran 3 trials × 10 scenarios; recall deltas are paired by scenario and bootstrapped over the 7 defect-seeded scenarios.

| Metric | V1 (JSON in prompt) | V2 initial | V2 final (all fields required) |
|--------|---------------------|------------|--------------------------------|
| Format pass rate | 120/120 | 119/120 | 120/120 |
| Schema retries | 4 | 4 (3 validation, 1 max_tokens) | 0 |
| Tagged recall, mean of 3 trials (SD) | 0.95 (0.04) | 0.81 (0.05) | 0.91 (0.05) |
| Recall change vs V1, paired [95% CI] | n/a | -0.14 [-0.40, +0.04] | -0.04 [-0.12, +0.05] |
| Seeded defects caught in all 3 trials | 14/16 | 11/16 | 12/16 |
| Strict precision | 0.11 to 0.12 | 0.10 to 0.11 | 0.10 to 0.11 |
| Gate outcome matches expected | 21/30 | 21/30 | 21/30 |
| Wall time per scenario | 92 s, sequential | 23 s, parallel | 21 s, parallel |
| Cost per scenario | $0.079 | $0.073 | $0.074 |

**Regression caught by the eval harness.** Initial V2 missed both `scn_007` defects in 3 of 3 trials (V1 caught 5 of 6) and emitted 26% fewer concerns. Cause: structured outputs emit required fields before optional ones, so the optional `concerns` list came after the summary `reasoning`. Fix: every field required. `scn_007` recovered in 2 of 3 trials, and recall moved to within 0.04 of V1.

**Limits.** Seven defect-seeded scenarios give wide intervals and detect only large effects; V2 final vs V1 is consistent with parity, not proof of it. A wrong-but-valid catalog ID is still possible, and strict precision measures it.

## V3 Results: Tool-Calling Agents vs. In-Prompt Context

V3 asks whether an agent harness with tool calling beats putting the same context in the prompt. Each scenario's artifacts now have short text in `eval/artifacts.yaml`, model-written from the scenario description with nothing taken from the seeded defects; a test enforces the second part. Control puts the artifact text in the prompt. Agent mode lists artifact names only and gives each role a strict `read_artifact` tool (input enum limited to that scenario's artifacts) in a tool-calling loop capped at 6 rounds; final answers keep structured outputs. Each mode ran 3 trials × 10 scenarios.

| Metric | V2 final (no artifact text) | Control (in prompt) | Agent (tool calling) |
|--------|-----------------------------|---------------------|----------------------|
| Tagged recall, mean of 3 trials (SD) | 0.91 (0.05) | 1.00 (0.00) | 1.00 (0.00) |
| Recall change vs V2, paired [95% CI] | n/a | +0.09 [+0.02, +0.18] | +0.09 [+0.02, +0.18] |
| Seeded defects caught in all 3 trials | 12/16 | 16/16 | 16/16 |
| Strict precision | 0.10 to 0.11 | 0.21 to 0.22 | 0.22 to 0.24 |
| Tool calls per role call | 0 | 0 | 2.4 (every artifact, 120 of 120) |
| Slowest role call per scenario | 21 s | 20 s | 24 s |
| Cost per scenario | $0.074 | $0.072 | $0.126 |

**Context, not tool calling, drove the gain.** Recall reached 1.00 and strict precision roughly doubled once artifact text was available, in either mode. The agents read every listed artifact on all 120 role calls, so the tool loop added no selectivity: identical recall at 75% higher cost and 20% higher latency. At one to three short artifacts per scenario, in-prompt context is the better design; tool-based retrieval earns its cost when context is too large to include or too numerous to read in full.

**Limits.** Recall is saturated, so this suite no longer separates the modes on recall; harder scenarios are the next step. Model-written artifacts that restate plainly worded descriptions make detection easier than real documents would. Gate-outcome accuracy is unchanged at 21/30 because the clean scenarios still draw approve-with-conditions votes.

## V4 Results: Retrieval and RAG

V4 builds the L3 retrieval layer and asks whether search over a real standards corpus finds what a security reviewer needs. The corpus is the full NIST SP 800-53 Rev. 5 catalog (public domain), fetched from a pinned commit and hash-checked: 1,014 active controls and enhancements, split into 1,086 chunks. One Postgres table serves both search arms: keyword search uses Postgres full-text search, and vector search uses pgvector cosine distance over `bge-small-en-v1.5` embeddings (the quantized ONNX build, 384 dimensions) with an exact scan, no approximate index. The hybrid arm fuses the top 50 from each with reciprocal rank fusion (k = 60) in a single SQL query. The labeled set is 20 queries: 5 that name a control, 10 that paraphrase a need in plain language, and 5 built from each scenario's security-reviewer view. The project owner judged relevance blind, from a pool of 426 candidates (the top 10 from every method plus the draft labels, sorted by control ID so the source was hidden), and the judgments are frozen as label v1. One scenario query had no relevant controls, so 19 are scored. Metrics are Recall@k and MRR at the control level (relevance is binary), with 95% percentile-bootstrap intervals (2,000 resamples, fixed seed); `python -m eval.retrieval.run_l3 --summarize` recomputes every number below from the per-query scores in `eval/retrieval/baseline.json`.

| Metric (queries) | Keyword (full-text) | Vector (pgvector) | Hybrid (RRF) |
|------------------|---------------------|-------------------|--------------|
| Recall@5, paraphrase (10) | 0.12 [0.00, 0.28] | 0.33 [0.13, 0.53] | 0.19 [0.03, 0.40] |
| Recall@10, paraphrase (10) | 0.26 [0.07, 0.47] | 0.52 [0.32, 0.72] | 0.38 [0.18, 0.57] |
| MRR, paraphrase (10) | 0.12 [0.03, 0.23] | 0.35 [0.15, 0.58] | 0.31 [0.10, 0.56] |
| Recall@5, scenario queries (4) | 0.08 [0.00, 0.25] | 0.00 | 0.12 [0.00, 0.38] |
| Recall@5, control named in query (5) | 0.50 [0.33, 0.77] | 0.80 [0.67, 0.93] | 0.57 [0.37, 0.80] |
| MRR, all scored queries (19) | 0.34 [0.16, 0.54] | 0.45 [0.25, 0.65] | 0.48 [0.27, 0.69] |

**Vector search beat keyword search on paraphrased needs.** Recall@5 was 0.33 against 0.12, and Recall@10 0.52 against 0.26, on queries such as "require a second factor when admins sign in" that share few words with the control text. The intervals barely overlap at n = 10, so this is the clearest result in the table.

**Fusion did not beat vector search at this size.** Hybrid's overall MRR (0.48) is within noise of vector search (0.45), and its recall trailed vector search on paraphrases, likely because reciprocal rank fusion gives equal weight to a keyword arm that misses most of them. Hybrid is not reported as the best method.

**Scenario-derived queries failed for every method.** Recall@5 was at most 0.12 on the four scored scenario queries. Every one begins with the same generic security preamble from the query builder, which pulls all four toward the same controls. Dropping it is the planned v2 change; it was found after the label-blind baseline, so it will be reported as a second iteration rather than folded into these numbers.

**Exact control IDs are a lookup, not retrieval quality.** Postgres's text parser splits "AU-11" into "au" and "-11", so control IDs written in a query are matched exactly before either search arm runs. That is why MRR is 1.00 on those five queries; recall stays below 1.00 because the owner also labeled related enhancements.

**A cross-encoder reranker did not improve on vector search.** This follows the standard retrieve-and-rerank pattern: a fast first stage returns a shortlist, and a cross-encoder, which reads the query and each passage together, reorders it ([Sentence-Transformers](https://sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html)). The second stage takes the vector arm's top 50 chunks and reorders them with [`ms-marco-MiniLM-L6-v2`](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2) (22.7M parameters, Xenova's ONNX export through fastembed, so no new dependency), keeping exact control-ID matches pinned first. The model file's revision and hash are pinned and checked on load, the same way the embedding model's are. It runs from the committed vectors with no database: the vector arm is reproduced in numpy and checked to match the pgvector baseline on every query before reranked scores are written. `python -m eval.retrieval.run_rerank` writes `eval/retrieval/rerank.json`.

| Metric (queries) | Vector | Vector + rerank | Paired change [95% CI] |
|------------------|--------|-----------------|------------------------|
| MRR, all scored queries (19) | 0.45 [0.25, 0.65] | 0.47 [0.25, 0.68] | +0.02 [-0.06, +0.13] |
| Recall@5, all (19) | 0.38 [0.21, 0.56] | 0.39 [0.22, 0.57] | +0.01 [-0.05, +0.09] |
| Recall@10, all (19) | 0.52 [0.32, 0.70] | 0.49 [0.28, 0.69] | -0.03 [-0.15, +0.10] |
| Recall@5, paraphrase (10) | 0.33 [0.13, 0.53] | 0.30 [0.07, 0.53] | |
| Recall@5, scenario queries (4) | 0.00 | 0.12 [0.00, 0.38] | |
| Pool recall: relevant controls anywhere in the top 50 | | 0.75 all; 0.83 paraphrase; 0.23 scenario | |
| Rerank latency per query (50 pairs, one CPU; one-off measurement, printed by the script, not stored) | | 4.1 s median | |

Reranking changed 10 of 19 queries, 5 for the better and 5 for the worse, so the net effect is consistent with zero. Pool recall separates two different failures:

- **Paraphrases: the reranker ordered badly.** 83% of the relevant controls were already in the pool, yet Recall@5 fell from 0.33 to 0.30. A likely reason is domain mismatch: the model was trained on MS MARCO, which pairs web search queries with short passages, while NIST controls are long, formal requirement text.
- **Scenario queries: the first stage is the bottleneck.** Only 23% of relevant controls reached the pool, so no reranker could recover them. The fix is the planned removal of the shared query preamble, not a better reranker. These queries are also long enough to be cut to the model's 512-token input limit.

**Not yet the industry-standard setup.** Anthropic's [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) study reranked a fused BM25 + embeddings pool (top 150 reranked, top 20 kept), and reranking cut its retrieval failure rate from 2.9% to 1.9%. Reranking the hybrid arm's pool needs Postgres and was not run here, so this row only reports reranking over vector search. Two more steps follow before reranking is ruled out. First, rerank the hybrid pool. Second, compare [`bge-reranker-base`](https://huggingface.co/BAAI/bge-reranker-base) (0.3B parameters, trained on multilingual pair data rather than MS MARCO alone) as a second model row, not as a replacement for this one. At about 4 seconds per query on CPU, reranking would add noticeable latency to each security-review call unless batched or run on a GPU.

**Reranking in the runtime path: opt-in, built for a paired trial.** `--mode rag` does not rerank by default, and with the flag off nothing changes: the reranker is not imported, its model is not loaded, and there is no new dependency. With `PD_RERANK=1` (or `default_retriever(rerank=True)`), the retriever takes the hybrid arm's top 50 and keeps exact control-ID matches first. The cross-encoder reorders the rest, and the retriever returns the same top five. The model is loaded once per process, and the runtime and the offline eval share one pinned, hash-checked copy (`rag/rerank.py`). The paired with/without end-to-end trial is set up but not yet run (see Running It).

**One Postgres store, not a separate vector database.** Postgres was already the only database in the author's projects, the CI service-container pattern already existed, and an exact scan doubles as the ground truth an approximate index would be measured against. This avoided two dependencies (Chroma and a BM25 library). An HNSW index is deferred until the corpus outgrows exact search.

**`--mode rag` design.** It is control mode plus the top five retrieved controls for the security/privacy reviewer only, since NIST 800-53 barely covers the other roles, which run as control. Keeping the artifact text means a comparison with V3 control isolates the effect of retrieval. The retrieval query is built from the project state, artifacts, and role, never from the scenario record that holds the seeded defects; tests check the function signature and that no seeded-defect ID or description appears verbatim in any query. Each concern's `references` field is narrowed per call to an enum of the chunk IDs actually shown, so a citation cannot point at a control the agent never saw. Anthropic's Citations feature cannot be combined with structured outputs, which is why validity is enforced by the schema instead. Groundedness (the L5 stand-in) is the share of concerns that cite a retrieved chunk; context relevance, scored separately, is the share of cited controls labeled relevant.

**RAG mode end to end: grounded citations, no recall gain, and a wider security scope.** 3 trials × 10 scenarios against V3 control, with the store on Neon Postgres + pgvector; the runs are in `eval/runs_v4/v4_rag/`, and `python -m eval.compare_rag` plus the `compare_trials` command in its docstring recompute every number here.

| Metric | V3 control | V4 rag |
|--------|------------|--------|
| Format pass rate / retries | 120/120, 0 | 120/120, 0 |
| Tagged recall, mean of 3 trials | 1.00 | 1.00 |
| Strict precision (per trial) | 0.21 / 0.22 / 0.21 | 0.23 / 0.23 / 0.24 |
| Security reviewer: seeded defects tagged, own role / other roles | 9 / 5 | 9 / 18 |
| Groundedness (L5 stand-in): security-reviewer concerns citing a retrieved chunk | n/a | 98% (169/172) |
| Context relevance: cited chunks labeled relevant (labeled scenarios) | n/a | 14% (18/125 cited chunks) |
| Cost per scenario | $0.072 | $0.078 (+8%) |

- **Recall could not move.** It was already 1.00 in V3 control, and the security reviewer's own defects were caught in every trial either way.
- **The precision gain is out-of-role tagging, not a better security review.** The security reviewer tagged other roles' seeded defects (vendor-call availability, unbounded compute, the ledger dependency cycle) 18 times against 5. Retrieved controls from families such as system and communications protection and contingency planning likely pulled it toward engineering concerns. Strict precision counts those as hits, so it rose; the persona judge would score the same concerns as encroachment.
- **Groundedness is high (98%); context relevance, scored separately, is low (14%).** Nearly every concern cites a chunk the reviewer was shown, but only 14% of cited chunks are controls the owner labeled relevant. That matches the retrieval layer's weakest result: scenario queries put only 23% of relevant controls in the top 50 (see the rerank table above). Better scenario queries, not more generation, are the next lever.

**Limits.** Samples of 10, 4, and 5 queries give wide, overlapping intervals (the four-query scenario row's intervals carry almost no information); read the table as direction, not proof. The keyword arm ranks with Postgres `ts_rank_cd`, which has no inverse-document-frequency term, so it is not BM25. The labeler had read the scenario answer key, which the label file discloses. The corpus is about 160k tokens and would fit in context, so the case for retrieval here is cost and selectivity rather than size: the full catalog would add roughly $0.48 of input to every role call, against a few cents for five chunks.

### How V4 Was Delivered

- **Success measures first.** Control-level Recall@k and MRR with intervals were fixed before retrieval was built. Draft labels were written before any search ran, then replaced by the owner's blind judgments and frozen as label v1; changing them requires a new label version.
- **Plan checked against the code before building.** A review of the plan against the runner changed the scope: rag mode is limited to the one role the corpus covers, keeps the artifact text so the comparison with V3 isolates retrieval, and builds its query from inputs that cannot carry the answer key.
- **Reuse over new infrastructure.** Postgres + pgvector replaced a planned Chroma store (see above), and the CI job reuses a Postgres service-container pattern already in use.
- **Spend gated.** The only paid step, a 3 × 10 rag-mode run (about $2.34 in the end), ran only after approval; the repo's rule is to ask before anything that calls the API. Everything else, including the regression gate, runs offline at no cost.
- **Security review with triage.** No blocking findings. Applied: the embedding model file is hash-checked on load, retrieval dependencies are pinned, and the store reloads whenever the corpus or vector files change.
- **Status stated as it is.** Unrun work is marked unrun, the null result on fusion is reported, and the scenario-query fix is listed as next rather than applied.

## Eval Integrity and Reproducibility

- **Answer key protected.** Claude Code permission deny rules block the coding agent's edit tools from changing scenarios, the defect catalog, artifacts, human labels, and recorded runs, a guard against test tampering by coding agents.
- **Regression gate.** A Stop hook keeps a Claude Code turn open while the offline tests fail. CI runs the same tests (output contract, tool loop, artifact-leak check) with read-only permissions and no secrets.
- **Reproducible.** `python -m eval.compare_trials --baseline v2 --configs v2 v3_control v3_agent` recomputes every V2 and V3 number from the 150 runs in `eval/trials/`; the V4 RAG numbers come from the 30 runs in `eval/runs_v4/v4_rag/` via `python -m eval.compare_rag` and the `compare_trials` command in its docstring.
- **Retrieval gate.** A separate CI job loads the committed corpus and vectors into a `pgvector/pgvector:pg16` service container, reruns all three search methods on the frozen labels, and fails if an overall score drops more than 0.01 below the committed baseline. The default test job stays database-free (`pg` marker in `pytest.ini`).
- **Pinned inputs.** The NIST catalog is fetched from a fixed commit and checked against its git blob hash; the embedding and reranker models' revisions and file hashes are verified on load, including that the cache's `refs/main` names the pinned revision, so the checked file is the one actually loaded; corpus and query vectors are committed, so CI needs no model download and no network.
- **Answer key kept out of retrieval.** The query builder accepts only what a role can see, and tests reject any query containing a seeded-defect ID or description.

## Architecture

The system has two layers: the simulator (which runs scenarios) and the evaluation harness (which measures the simulator). The harness is organized into three communication pillars over five engineering layers.

| Pillar | Layer(s) | What it measures |
|--------|----------|------------------|
| Structural Integrity | L1: Schema validity | Whether agent outputs conform to the Pydantic schema |
| Behavioral Fidelity | L4: Persona fidelity | Whether agents stay in their assigned role |
| Functional Accuracy & Unit Economics | L2: Defect detection | Precision and recall on seeded defects |
| | L3: Retrieval quality | Recall@k, MRR on retrieved NIST SP 800-53 controls, against frozen owner-judged labels |
| | L5: Groundedness | Rate of assertions traceable to project state or retrieved context |
| | Cost | Dollars per full lifecycle simulation |

Phase 1 (V1 baseline) implements L1, L2, and cost. The L4 persona judge shipped ahead of schedule with human-validated calibration. V2 changed how outputs are decoded, V3 tested tool-calling agents against in-prompt context, and V4 built L3 plus an L5 stand-in (see V2 to V4 Results): groundedness measured as citation rate on the end-to-end RAG trial, where 98% of security-reviewer concerns cite a retrieved chunk, with context relevance scored separately at 14%. Citation validity is enforced by the schema. The full L5 measure, an unsupported-assertion rate from a calibrated judge that checks each claim against its cited chunk, is next.

## Methodology

A few design decisions matter more than the numbers themselves, and are worth understanding before reading the table closely.

**Closed-enum schemas.** Every choice the model can make at a structural decision point (agent role, gate stage, severity, decision verdict, persona verdict) is a Python enum with `extra="forbid"` enforcement. Without this, hallucinated field values silently pass validation and the L1 metric becomes meaningless. Schema rigor is what makes L1 measure anything at all.

**The defect catalog is vocabulary, not an answer key.** Agents are shown a catalog of 29 canonical defect IDs and asked to tag their concerns with the matching ID when applicable. Any single scenario seeds 0 to 3 defects from that catalog, so the agent receives a vocabulary rather than the list of correct answers. This is what makes L2 scoring deterministic without relying on fuzzy text matching between agent prose and seeded-defect descriptions.

**Strict precision is the floor.** Every concern that does not match a seeded defect ID is counted as a false positive by the strict scorer. In practice these unmatched concerns fall into three categories: real-but-unseeded catches, persona drift (an agent flagging something outside its role), and true noise. The triage workflow distinguishes them by asking three questions of each: does the project state actually support the concern, is the concern in the agent's domain, and is the concern a defect or a wish. The result of triage is a precision number meaningfully higher than the strict floor.

**The judge was calibrated against human labels before its scores were trusted.** The L4 persona judge uses a discrete categorical rubric (in-persona / partial / out-of-persona) and additionally names which role's domain a drifting concern reaches into. Before any judge score entered this README, the judge was run against 45 hand-labeled agent turns sampled across all scenarios and roles: 0.78 raw agreement, 0.67 Cohen's kappa, 0.75 weighted kappa, "substantial" on the Landis & Koch scale. The confusion matrix shows every disagreement is adjacent-category (in-persona vs partial, partial vs out); there are zero opposite-corner disagreements. The judge is reliable on clear cases and negotiates only the same fuzzy boundary a human labeler does. Forty-five labels is a small set, so the kappa carries a wide interval. An uncalibrated judge is an unmeasured instrument.

**Persona drift is asymmetric, and the asymmetry is informative.** In-persona rates by role: security/privacy 0.91, FinOps/legal 0.80, engineering lead 0.63, PM 0.55. The roles with crisp regulatory vocabularies hold persona; the roles whose domains naturally blur into everything bleed. The dominant leaks are PM into engineering territory and the engineering lead into security and FinOps territory. This quantifies which persona prompts need tightening in V2 and in which direction.

**Clean scenarios aren't clean.** Three of the 10 scenarios were designed as "clean" precision negatives. In practice, all three were either blocked or approved-with-conditions because the agents found legitimate gaps. This is honest behavior for a multi-agent review system and the response is to redefine "clean" as "no `blocking`-severity flags" rather than "zero concerns." Real gate reviews work this way.

**One V1 miss was a measurement artifact, not a detection failure.** On the circular-dependency scenario (`scn_007`), the engineering lead identified both seeded defects but combined them into a single concern in its `defect_id` field, leaving the second seeded defect "uncaught" by the tagged-recall scorer. Manual review of the agent's `reasoning` field shows the defect was explicitly identified. A "one defect per concern" constraint would close this gap; V2's structured outputs do not enforce it yet.

## Open Targets

Status of the V1 failure modes after V2 and V3:

- Done in V2: L1 retries fell from 4 across three V1 trials to 0 across three V2 trials (120 agent calls each) with grammar-constrained structured outputs (V2 Results).
- Tagged recall matched true recall (1.00) in V3 once artifact text was available; the one-defect-per-concern constraint is still unbuilt and matters once harder scenarios move recall off the ceiling.
- Strict precision rose from 0.10 to 0.11 in V1 and V2 to 0.21 to 0.24 in V3 once artifact text was available. The remaining lever is persona-prompt tightening now targeted by the measured drift asymmetry (PM at 0.55 and engineering lead at 0.63 in-persona are the weak prompts; their dominant leak directions are documented above).
- Retrieval (V4): drop the shared preamble from scenario queries and report it as a second iteration on the same frozen labels; add an HNSW index only when the corpus outgrows exact search, measured against the exact-scan results; run the paired with/without rerank trial on the hybrid pool (the `PD_RERANK` flag is built; the run needs Postgres and API spend), and compare `bge-reranker-base` against the MiniLM row.
- A cross-cutting "release coordinator" agent for systemic concerns (dependency cycles, sequencing, multi-service coordination) is lower priority: the roles missed `scn_007` from project state alone (initial V2: 0 of 6), but caught it in 3 of 3 V3 trials once artifact text was available.

## Repository Layout

```
.
├── core_engine/
│   └── schemas.py              # Pydantic models shared by the simulator and harness
├── eval/
│   ├── defect_catalog.yaml     # 29 canonical defect IDs
│   ├── artifacts.yaml          # Artifact text for V3 (model-written from scenario descriptions)
│   ├── scenarios/              # 10 YAML test fixtures
│   ├── runners/
│   │   └── run_scenario.py     # Runs one scenario; --mode v2, control, agent, or rag
│   ├── metrics/
│   │   ├── schema.py           # L1 scorer
│   │   ├── defects.py          # L2 scorer
│   │   ├── retrieval.py        # L3: control-level Recall@k, MRR, bootstrap intervals
│   │   ├── citations.py        # Citation rate and relevance for rag runs
│   │   └── persona.py          # L4 aggregator: in-persona rate, encroachment, flag partition
│   ├── retrieval/
│   │   ├── queries.yaml        # 20 labeled queries, owner-judged, frozen as label v1
│   │   ├── run_l3.py           # Keyword vs vector vs hybrid; writes baseline.json
│   │   ├── baseline.json       # Committed L3 baseline and per-query scores
│   │   ├── run_rerank.py       # Cross-encoder rerank of the vector top 50; writes rerank.json
│   │   └── rerank.json         # Reranked scores, paired change vs baseline.json, pool recall
│   ├── judges/
│   │   ├── persona_judge.py    # L4 discrete-rubric judge
│   │   └── judge_validation/   # 45 human-labeled turns + agreement scorer
│   ├── runs/                   # V1 baseline ScenarioRun JSONs (read-only)
│   ├── trials/                 # 3-trial runs behind the V2 and V3 Results tables
│   ├── runs_v4/v4_rag/         # 3-trial rag-mode runs behind the V4 RAG table (read-only)
│   ├── runs_persona/           # Per-scenario judge verdicts
│   ├── report.py               # Aggregates L1 + L2 into the master table
│   ├── compare_trials.py       # Recomputes the V2 and V3 Results tables from eval/trials/
│   ├── compare_rag.py          # Security-reviewer tags and citation metrics for the V4 RAG table
│   └── report.md               # Latest generated report
├── rag/
│   ├── corpus/                 # NIST catalog builder (pinned, hash-checked), chunks, embeddings, manifest
│   ├── store/                  # Postgres + pgvector schema and hybrid search
│   ├── embed.py                # bge-small embeddings via fastembed; model hash verified
│   ├── query.py                # Retrieval query from the role's view only
│   ├── fusion.py               # Reciprocal rank fusion reference
│   ├── rerank.py               # Pinned cross-encoder, shared by the eval and the opt-in runtime rerank
│   └── retriever.py            # Runtime retriever for --mode rag (PD_RERANK=1 turns on reranking)
├── tests/                      # Offline tests (output contract, tool loop, artifact leaks, retrieval); pg tests in CI
├── .github/workflows/ci.yml    # Runs the tests on push and pull request
├── .claude/settings.json       # Claude Code permission rules and Stop-hook test gate
├── CLAUDE.md                   # Commands and rules for Claude Code sessions
└── docs/
    └── evaluation-harness-spec.md   # Internal spec for the eval harness
```

## Running It

Setup:

```bash
pip install anthropic langchain-core langgraph pydantic pyyaml python-dotenv pytest
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env
```

Run the offline tests (no API key needed):

```bash
python -m pytest -q
```

Run one scenario (writes to `eval/runs_v2/`; `eval/runs/` holds the V1 baseline). `--mode control` adds artifact text to the prompt; `--mode agent` gives the roles the `read_artifact` tool:

```bash
python -m eval.runners.run_scenario eval/scenarios/scn_001_pii_logging.yaml --mode agent
```

Run the full suite:

```bash
for f in eval/scenarios/scn_*.yaml; do
    python -m eval.runners.run_scenario "$f"
done
```

Score and generate the report (`--runs-dir eval/runs` scores the V1 baseline):

```bash
python -m eval.report --runs-dir eval/runs_v2 --out eval/report_v2.md
python -m eval.compare_trials --baseline v2 --configs v2 v3_control v3_agent
```

Retrieval (L3 and `--mode rag`). Install `pip install -r requirements-rag.txt` and point `PD_PG_DSN` at a throwaway Postgres with pgvector (loading creates and truncates a `chunks` table):

```bash
python -m pytest -m pg                       # store tests and the L3 regression gate
python -m eval.retrieval.run_l3              # rerun keyword vs vector vs hybrid; writes baseline.json
python -m eval.retrieval.run_l3 --summarize  # recompute means and intervals, no database
python -m eval.runners.run_scenario eval/scenarios/scn_001_pii_logging.yaml --mode rag  # paid API call
python -m eval.retrieval.run_rerank          # offline rerank comparison; downloads the reranker once
```

Paired rerank trial (paid; not yet run). Run the same scenarios twice, into new folders, once with reranking and once without. Run records do not store the flag, so the folder name is the label:

```bash
python -m eval.runners.run_scenario eval/scenarios/scn_001_pii_logging.yaml --mode rag --output-dir eval/runs_v4/<no_rerank>/t1
PD_RERANK=1 python -m eval.runners.run_scenario eval/scenarios/scn_001_pii_logging.yaml --mode rag --output-dir eval/runs_v4/<rerank>/t1
python -m eval.compare_trials --trials-dir eval --baseline runs_v4/<no_rerank> --configs runs_v4/<no_rerank> runs_v4/<rerank>
```

Rebuilding the corpus or vectors downloads the NIST catalog and the embedding model once: `python -m rag.corpus.build`, `python -m rag.embed`, `python -m eval.retrieval.run_l3 --embed-queries`.

Judge persona fidelity and validate the judge (L4):

```bash
python -m eval.metrics.persona
python -m eval.judges.judge_validation.score_agreement
```

The V1 table at the top of this README is produced by those commands. Each scenario costs approximately $0.08 on Claude Sonnet at the time of this baseline; the full suite is around $0.80. Judging all 301 concerns with an Opus-class judge cost approximately $5, so re-judging is cached per scenario and only re-runs with `--force`.

## Related Project

[ar-postcard-studio](https://github.com/kevin-ayalaaragon/ar-postcard-studio) runs on the same Postgres platform (Neon in production, a Postgres service container in CI); V4 reused that pattern instead of adding a vector database. It also carries this portfolio's API work: a read-only, admin-only GraphQL API with query cost limits, documented in its [ADR-0013](https://github.com/kevin-ayalaaragon/ar-postcard-studio/blob/main/docs/adr/0013-graphql-admin-api.md).
