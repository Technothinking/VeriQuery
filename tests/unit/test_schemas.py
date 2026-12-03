from typing import get_type_hints

import pytest
from pydantic import ValidationError

from analytics_agent.schemas.answer import Citation, CriticVerdict, FinalAnswer
from analytics_agent.schemas.api import ApprovalDecision, AskRequest, HealthResponse
from analytics_agent.schemas.eval import EvalCaseModel
from analytics_agent.schemas.gateway import ChatRequest
from analytics_agent.schemas.guardrails import GuardrailEvent
from analytics_agent.schemas.plan import Plan, SubTask
from analytics_agent.schemas.sql import QueryResult, SQLCandidate, ValidationReport
from analytics_agent.schemas.state import AgentState

pytestmark = pytest.mark.week1


def test_plan_defaults_and_validation():
    plan = Plan(question_type="why", subtasks=[SubTask(id="t1", goal="confirm the change")])
    assert plan.subtasks[0].status == "todo"
    assert plan.assumptions == []
    with pytest.raises(ValidationError):
        Plan(question_type="nonsense")


def test_default_lists_are_not_shared():
    a, b = Plan(question_type="simple"), Plan(question_type="simple")
    a.assumptions.append("x")
    assert b.assumptions == []


def test_sql_models():
    c = SQLCandidate(sql="SELECT 1 LIMIT 1", rationale="test")
    assert c.attempt == 1 and c.tables_used == []
    v = ValidationReport(passed=False, violations=["blocked_column:email"])
    assert not v.needs_approval
    r = QueryResult(query_id="q1", columns=["a"], rows=[[1]], row_count=1, exec_ms=3)
    assert r.error is None


def test_critic_issues_are_restricted():
    assert CriticVerdict(ok=False, issues=["join_fanout"]).issues == ["join_fanout"]
    with pytest.raises(ValidationError):
        CriticVerdict(ok=False, issues=["made_up_issue"])


def test_final_answer_confidence_bounds():
    ok = FinalAnswer(
        summary="s", findings=[Citation(claim="c", query_id="q1", value=0.42)], confidence=0.8
    )
    assert ok.findings[0].query_id == "q1"
    for bad in (-0.1, 1.5):
        with pytest.raises(ValidationError):
            FinalAnswer(summary="s", confidence=bad)


def test_guardrail_event_literals():
    assert GuardrailEvent(stage="sql", rule="blocked_column", action="block").details == {}
    with pytest.raises(ValidationError):
        GuardrailEvent(stage="network", rule="r", action="block")
    with pytest.raises(ValidationError):
        GuardrailEvent(stage="sql", rule="r", action="delete")


def test_guardrail_literals_match_db_constraints():
    from analytics_agent.db.models import GuardrailEvent as Row

    sql = " ".join(str(c.sqltext) for c in Row.__table_args__)
    for value in ("input", "sql", "output", "block", "redact", "rewrite", "flag"):
        assert f"'{value}'" in sql


def test_agent_state_has_list_reducers():
    from operator import add

    hints = get_type_hints(AgentState, include_extras=True)
    for key in ("sql_candidates", "results", "findings", "guardrail_events"):
        assert hints[key].__metadata__ == (add,), key
    assert "cost_so_far" in hints and "final_answer" in hints


def test_api_and_gateway_models():
    assert AskRequest(user_id="analyst_1", question="Why did repeats drop?").user_id
    with pytest.raises(ValidationError):
        AskRequest(user_id="u", question="x")
    assert ApprovalDecision(decision="approved", decided_by="me").decision == "approved"
    assert HealthResponse(status="ok", version="0.1.0").database == "unchecked"
    with pytest.raises(ValidationError):
        ChatRequest(tier="fast", messages=[])
    with pytest.raises(ValidationError):
        ChatRequest(tier="cheap", messages=[{"role": "user", "content": "hi"}])


def test_eval_case_model():
    case = EvalCaseModel(case_id="c1", category="why", question="Why did repeats drop?")
    assert case.tags == [] and case.gold_sql is None
