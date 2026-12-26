# ProgramDynamics

## Commands
- Install: `pip install anthropic langchain-core langgraph pydantic pyyaml python-dotenv pytest`
- Tests (no API calls): `python -m pytest -q`; one file: `python -m pytest tests/test_runner_contract.py -q`
- One scenario (paid API call, needs `ANTHROPIC_API_KEY` in `.env`): `python -m eval.runners.run_scenario eval/scenarios/<file>.yaml --mode v2|control|agent|rag --output-dir eval/runs_v2` (`rag` also needs `PD_PG_DSN` and `requirements-rag.txt`; only the security reviewer retrieves, other roles run as control)
- Report: `python -m eval.report --runs-dir eval/runs_v2`; V2/V3 comparison: `python -m eval.compare_trials --baseline v2 --configs v2 v3_control v3_agent`
- Retrieval (L3) deps: `pip install -r requirements-rag.txt`. Store tests need Postgres + pgvector: `PD_PG_DSN=postgresql://... python -m pytest -m pg` (skipped by default via pytest.ini). `PD_PG_DSN` must point at a throwaway database: loading creates and truncates a `chunks` table
- Rebuild retrieval artifacts (downloads; commit the outputs): `python -m rag.corpus.build`, `python -m rag.embed`, `python -m eval.retrieval.run_l3 --embed-queries`; baseline: `python -m eval.retrieval.run_l3` (needs `PD_PG_DSN`); rerank comparison: `python -m eval.retrieval.run_rerank` (no database; downloads the reranker once)
- RAG trial (paid): `run_scenario ... --mode rag --output-dir eval/runs_v4/<new_folder>/t<N>` (recorded folders are read-only, so a new trial gets a new folder); compare with V3 control: `python -m eval.compare_trials --trials-dir eval --baseline trials/v3_control --configs trials/v3_control runs_v4/v4_rag` and `python -m eval.compare_rag`

## Rules
- Agent output shape is defined only by the Pydantic models in `core_engine/schemas.py`; the API enforces it through `output_config`, so prompts carry no format instructions.
- The eval answer key (`eval/scenarios/`, `eval/defect_catalog.yaml`, `eval/judges/judge_validation/` labels), the scenario inputs in `eval/artifacts.yaml`, and recorded runs in `eval/runs/`, `eval/trials/` and `eval/runs_v4/` are read-only; permission rules in `.claude/settings.json` block edits.
- Ask before running anything that calls the API; each scenario run costs money.
