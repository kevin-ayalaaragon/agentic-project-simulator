"""Check run_scenario's result order with a stubbed call_agent; no API calls."""

import time
from pathlib import Path

from core_engine.schemas import AgentResponse, AgentRole, GateDecision, GateOutcome, TokenUsage
from eval.runners import run_scenario as rs

SCENARIO = Path("eval/scenarios/scn_001_pii_logging.yaml")
# Seconds each role takes: the finish order (eng, finops, security, pm) differs from the role order and from alphabetical node order.
DELAY = {AgentRole.PM: 0.15, AgentRole.ENGINEERING_LEAD: 0.0, AgentRole.SECURITY_PRIVACY: 0.1, AgentRole.FINOPS_LEGAL: 0.05}


def test_results_follow_role_order_whatever_order_the_reviews_finish(tmp_path, monkeypatch):
    def stub(client, agent, scenario, catalog, mode="v2", retriever=None):
        time.sleep(DELAY[agent])
        usage = TokenUsage(prompt_tokens=1, completion_tokens=1, latency_ms=list(AgentRole).index(agent),
                           cost_usd=0.0, model="stub", mode=mode)
        if agent is AgentRole.FINOPS_LEGAL:  # a review that fails both attempts
            return None, usage, ["validation", "validation"]
        response = AgentResponse(agent=agent, gate=scenario.project_state.stage, decision=GateDecision.APPROVE,
                                 concerns=[], reasoning="Stub review with no concerns raised.")
        return response, usage, []

    monkeypatch.setattr(rs, "call_agent", stub)
    monkeypatch.setattr(rs, "Anthropic", lambda: None)

    run = rs.run_scenario(SCENARIO, tmp_path)

    roles = [AgentRole.PM, AgentRole.ENGINEERING_LEAD, AgentRole.SECURITY_PRIVACY]
    assert [r.agent for r in run.gate_results[0].agent_responses] == roles
    assert [u.latency_ms for u in run.usage] == [0, 1, 2, 3]
    assert run.schema_failure_causes == ["validation", "validation"]
    assert run.final_outcome == GateOutcome.APPROVED
