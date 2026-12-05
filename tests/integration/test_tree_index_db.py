import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from analytics_agent.db.session import get_rw_engine
from analytics_agent.rag.tree_index import builder

pytestmark = [pytest.mark.week2, pytest.mark.integration]
load_dotenv()

DD, MX = "test_dictionary", "test_metrics"


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    with get_rw_engine().begin() as conn:
        conn.execute(
            text("DELETE FROM app.tree_nodes WHERE doc_id IN (:a, :b)"), {"a": DD, "b": MX}
        )


def _build(which=("dd", "mx")):
    roots = []
    if "dd" in which:
        roots.append(builder.load_dictionary_tree(DD))
    if "mx" in which:
        roots.append(builder.load_metrics_tree(MX))
    for r in roots:
        builder.summarize_tree(r, builder.OfflineSummarizer(), progress=False)
        builder.persist(r)
    return roots


def _rows():
    with get_rw_engine().connect() as conn:
        return (
            conn.execute(
                text(
                    "SELECT node_id, doc_id, parent_id, level, path, summary "
                    "FROM app.tree_nodes WHERE doc_id IN (:a, :b)"
                ),
                {"a": DD, "b": MX},
            )
            .mappings()
            .all()
        )


def test_persisted_tree_matches_spec():
    roots = _build()
    rows = _rows()
    assert len(rows) == sum(1 for r in roots for _ in r.walk())

    by_id = {r["node_id"]: r for r in rows}
    for doc in (DD, MX):
        doc_rows = [r for r in rows if r["doc_id"] == doc]
        assert sum(1 for r in doc_rows if r["parent_id"] is None) == 1
        paths = [r["path"] for r in doc_rows]
        assert len(paths) == len(set(paths))
    for r in rows:
        assert r["summary"]
        if r["parent_id"] is not None:
            parent = by_id[r["parent_id"]]
            assert parent["doc_id"] == r["doc_id"]
            assert r["level"] == parent["level"] + 1


def test_rebuild_is_idempotent_and_scoped_to_one_doc():
    _build()
    first = len(_rows())
    _build()
    assert len(_rows()) == first

    mx_before = sum(1 for r in _rows() if r["doc_id"] == MX)
    _build(which=("dd",))
    assert sum(1 for r in _rows() if r["doc_id"] == MX) == mx_before
    assert len(_rows()) == first
