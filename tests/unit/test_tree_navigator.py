from types import SimpleNamespace

import pytest

from analytics_agent.core.errors import GatewayError
from analytics_agent.rag.tree_index import builder
from analytics_agent.rag.tree_index.models import TreeNodeSpec
from analytics_agent.rag.tree_index.navigator import (
    Choice,
    KeywordChooser,
    LLMChooser,
    TreeNavigator,
    _parse_selection,
)

pytestmark = pytest.mark.week2


@pytest.fixture
def trees():
    dd, mx = builder.load_dictionary_tree(), builder.load_metrics_tree()
    for root in (dd, mx):
        builder.summarize_tree(root, builder.OfflineSummarizer(), progress=False)
    return {"data_dictionary": dd, "metrics": mx}


class ScriptedChooser:
    """Picks children by title, keyed by the parent's path. Unlisted nodes pick nothing."""

    def __init__(self, picks, llm_calls=0):
        self.picks, self.llm_calls, self.calls = picks, llm_calls, []

    def choose(self, question, node, limit, run_id=None):
        self.calls.append(node.path)
        wanted = self.picks.get(node.path, [])
        return Choice([c for c in node.children if c.title in wanted], "scripted", self.llm_calls)


ORDERS_PICKS = {
    "data_dictionary": ["orders"],
    "data_dictionary/orders": ["orders"],
    "data_dictionary/orders/orders": ["orders.total_amount", "orders: join rules"],
}


def test_descent_returns_leaf_with_provenance(trees):
    nav = TreeNavigator(trees, ScriptedChooser(ORDERS_PICKS))
    res = nav.navigate("net revenue?", doc_ids=["data_dictionary"])
    base = "data_dictionary/orders/orders"
    assert res.paths("context") == [base]
    assert set(res.paths("leaf")) == {f"{base}/total_amount", f"{base}/join_rules"}
    leaf = next(h for h in res.hits if h.path.endswith("total_amount"))
    assert leaf.trail == ["Data dictionary", "orders", "orders", "orders.total_amount"]
    assert leaf.kind == "column" and "total_amount" in leaf.content
    assert res.hits[0].role == "context" and res.hits[0].kind == "table"
    assert res.to_dicts()[0]["source"] == "tree"


def test_single_child_is_descended_without_a_chooser_call(trees):
    chooser = ScriptedChooser(
        {
            "data_dictionary": ["customers"],
            "data_dictionary/customers/customers": ["customers.email"],
        }
    )
    res = TreeNavigator(trees, chooser).navigate("emails?", doc_ids=["data_dictionary"])
    assert chooser.calls == ["data_dictionary", "data_dictionary/customers/customers"]
    assert any(s.path == "data_dictionary/customers" and s.method == "auto" for s in res.steps)
    assert res.paths("leaf") == ["data_dictionary/customers/customers/email"]


def test_depth_cap_stops_descent(trees):
    nav = TreeNavigator(trees, ScriptedChooser(ORDERS_PICKS), max_depth=2)
    res = nav.navigate("q", doc_ids=["data_dictionary"])
    assert res.paths() == ["data_dictionary/orders/orders"]
    assert res.hits[0].kind == "table" and res.hits[0].role == "leaf"


def test_empty_selection_prunes_branch(trees):
    res = TreeNavigator(trees, ScriptedChooser({})).navigate("q", doc_ids=["data_dictionary"])
    assert res.hits == [] and len(res.steps) == 1


def test_llm_call_budget_switches_to_keyword(trees):
    chooser = ScriptedChooser({"data_dictionary": ["orders"]}, llm_calls=1)
    nav = TreeNavigator(trees, chooser, max_llm_calls=1)
    res = nav.navigate("orders total amount", doc_ids=["data_dictionary"])
    assert res.llm_calls == 1 and chooser.calls == ["data_dictionary"]
    assert "keyword_budget" in {s.method for s in res.steps}


def test_keyword_chooser_picks_domain(trees):
    out = KeywordChooser().choose("sales transactions", trees["data_dictionary"], 2)
    assert "orders" in [c.title for c in out.children] and out.method == "keyword"


def test_keyword_chooser_picks_metric(trees):
    out = KeywordChooser().choose("what is the item level return rate", trees["metrics"], 2)
    assert out.children[0].title == "return_rate_items"


# ---------------------------------------------------------------- LLM chooser
class FakeClient:
    def __init__(self, content=None, exc=None):
        self.content, self.exc, self.messages, self.kw = content, exc, [], {}

    def chat(self, messages, **kw):
        self.messages.append(messages)
        self.kw = kw
        if self.exc:
            raise self.exc
        return SimpleNamespace(content=self.content)


def _parent():
    kids = [
        TreeNodeSpec("d", t, 2, f"d/p/{t}", "table", summary=f"about {t.lower()}")
        for t in ("A", "B", "C")
    ]
    return TreeNodeSpec("d", "P", 1, "d/p", "domain", summary="parent summary", children=kids)


def test_llm_chooser_parses_choice_and_builds_prompt():
    client = FakeClient('{"select": [2]}')
    out = LLMChooser(client=client).choose("q?", _parent(), 3)
    assert [c.title for c in out.children] == ["B"]
    assert out.method == "llm" and out.llm_calls == 1
    user = client.messages[0][1]["content"]
    assert "Question: q?" in user and "2. B: about b" in user and "d/p" in user
    assert client.kw["tier"] == "fast" and client.kw["caller"] == "tree_navigator"


def test_llm_chooser_handles_fences_limit_and_out_of_range():
    fenced = '```json\n{"select": [1, 3, 9]}\n```'
    out = LLMChooser(client=FakeClient(fenced)).choose("q", _parent(), 5)
    assert [c.title for c in out.children] == ["A", "C"]
    out = LLMChooser(client=FakeClient('{"select": [1, 2, 3]}')).choose("q", _parent(), 2)
    assert [c.title for c in out.children] == ["A", "B"]


def test_llm_chooser_falls_back_on_unparsable_answer():
    out = LLMChooser(client=FakeClient("I think the second one")).choose("about b", _parent(), 2)
    assert out.method == "keyword_fallback" and out.llm_calls == 1


def test_llm_chooser_falls_back_on_gateway_error():
    out = LLMChooser(client=FakeClient(exc=GatewayError("down"))).choose("about b", _parent(), 2)
    assert out.method == "keyword_fallback" and out.llm_calls == 0


def test_llm_chooser_empty_selection_is_respected():
    out = LLMChooser(client=FakeClient('{"select": []}')).choose("q", _parent(), 3)
    assert out.children == [] and out.method == "llm"


def test_parse_selection():
    assert _parse_selection('{"select": [1, 2]}', 3) == [1, 2]
    assert _parse_selection("[2]", 3) == [2]
    assert _parse_selection('{"select": ["1", 5, true, 1]}', 3) == [1]
    assert _parse_selection("no json here", 3) is None
    assert _parse_selection('{"other": [1]}', 3) is None


# ---------------------------------------------------------------- Runnable and errors
def test_runnable_interface(trees):
    pytest.importorskip("langchain_core")
    nav = TreeNavigator(trees, ScriptedChooser({"metrics": ["repeat_purchase_rate_90d"]}))
    run = nav.as_runnable()
    out = run.invoke({"question": "q", "doc_ids": ["metrics"]})
    assert [h.path for h in out.hits] == ["metrics/repeat_purchase_rate_90d"]
    assert "SELECT" in out.hits[0].content
    batch = run.batch(
        [{"question": "a", "doc_ids": ["metrics"]}, {"question": "b", "doc_ids": ["metrics"]}]
    )
    assert len(batch) == 2


def test_unknown_doc_id_is_rejected(trees):
    with pytest.raises(ValueError):
        TreeNavigator(trees, ScriptedChooser({})).navigate("q", doc_ids=["nope"])
