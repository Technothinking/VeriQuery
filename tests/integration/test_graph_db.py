import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from analytics_agent.agents.checkpointer import open_checkpointer
from analytics_agent.agents.graph import run_question
from analytics_agent.db.session import get_rw_engine
from tests.fakes import FakeGateway, FakeRetriever

pytestmark = [pytest.mark.week3, pytest.mark.integration]
load_dotenv()


def test_noop_run_is_recorded_and_checkpointed():
    with open_checkpointer() as saver:
        state = run_question(
            "no-op smoke question",
            "pytest",
            checkpointer=saver,
            client=FakeGateway(),
            retriever=FakeRetriever(),
        )
        run_id = state["run_id"]
        config = {"configurable": {"thread_id": run_id}}
        try:
            with get_rw_engine().connect() as conn:
                params = {"r": run_id}
                status, finished = conn.execute(
                    text("SELECT status, finished_at FROM app.runs WHERE run_id = :r"), params
                ).one()
                nodes = (
                    conn.execute(
                        text("SELECT node FROM app.run_steps WHERE run_id = :r ORDER BY step_id"),
                        params,
                    )
                    .scalars()
                    .all()
                )
            assert status == "completed" and finished is not None
            assert nodes[0] == "input_guard" and nodes[-1] == "persist"
            assert {"generate", "validate", "execute"} <= set(nodes)
            assert saver.get_tuple(config) is not None
        finally:
            saver.delete_thread(run_id)
            with get_rw_engine().begin() as conn:  # run_steps go with it (cascade)
                conn.execute(text("DELETE FROM app.runs WHERE run_id = :r"), {"r": run_id})
