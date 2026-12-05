import json

import httpx
import pytest
import yaml

from analytics_agent.core.config import PROJECT_ROOT
from analytics_agent.data_gen.generate_warehouse import TABLES
from analytics_agent.rag.tree_index import builder
from analytics_agent.rag.tree_index.models import TreeNodeSpec

pytestmark = pytest.mark.week2


@pytest.fixture(scope="module")
def dd():
    return builder.load_dictionary_tree()


@pytest.fixture(scope="module")
def metrics():
    return builder.load_metrics_tree()


def _by_path(root, path):
    return next(n for n in root.walk() if n.path == path)


def _leaf():
    return TreeNodeSpec(
        "d",
        "orders.status",
        3,
        "d/orders/orders/status",
        "column",
        content="Column: orders.status\nDescription: Final order status.",
    )


# ---------------------------------------------------------------- tree shape
def test_dictionary_tree_shape(dd):
    assert dd.level == 0 and dd.kind == "root"
    assert [c.title for c in dd.children] == [
        "customers",
        "marketing",
        "orders",
        "products",
        "returns",
    ]
    tables = [t.title for d in dd.children for t in d.children]
    assert sorted(tables) == sorted(TABLES)


def test_every_warehouse_column_has_a_leaf(dd):
    cols = [n for n in dd.walk() if n.kind == "column"]
    assert len(cols) == sum(len(c) for c in TABLES.values())
    assert all(not n.children for n in cols)


def test_paths_unique_and_levels_consistent(dd, metrics):
    for root in (dd, metrics):
        paths = [n.path for n in root.walk()]
        assert len(paths) == len(set(paths))
        for node in root.walk():
            for child in node.children:
                assert child.level == node.level + 1
                assert child.path.startswith(node.path + "/")
                assert child.doc_id == root.doc_id


def test_column_content_is_exact(dd):
    email = _by_path(dd, "data_dictionary/customers/customers/email")
    assert "BLOCKED" in email.content
    status = _by_path(dd, "data_dictionary/orders/orders/status")
    assert "cancelled" in status.content
    category = _by_path(dd, "data_dictionary/products/products/category")
    assert "Home & Kitchen" in category.content


def test_metric_leaves_carry_exact_sql(metrics):
    raw = yaml.safe_load(
        (PROJECT_ROOT / "data" / "knowledge" / "metric_definitions.yaml").read_text(
            encoding="utf-8"
        )
    )["metrics"]
    assert {c.title for c in metrics.children} == {m["id"] for m in raw}
    for m in raw:
        node = _by_path(metrics, f"metrics/{m['id']}")
        assert m["sql_pattern"].strip() in node.content
        assert node.kind == "metric" and node.level == 1


def test_no_node_leaks_the_planted_answer(dd, metrics):
    for root in (dd, metrics):
        for n in root.walk():
            low = n.content.lower()
            assert not ("paid_social" in low and "home & kitchen" in low), n.path


# ---------------------------------------------------------------- summaries
def test_fallback_summary_for_every_node(dd, metrics):
    for root in (dd, metrics):
        for n in root.walk():
            s = builder.fallback_summary(n)
            assert s and len(s) <= 300


def test_summaries_are_written_bottom_up():
    root = builder.load_dictionary_tree()

    class Recorder:
        def summarize(self, node):
            if node.children:
                assert all(c.summary for c in node.children), node.path
            return f"summary of {node.title}"

    builder.summarize_tree(root, Recorder(), progress=False)
    assert all(n.summary for n in root.walk())


def test_parent_prompt_contains_children_summaries():
    root = builder.load_dictionary_tree()
    domain = root.children[0]
    for c in domain.children:
        c.summary = f"S-{c.title}"
    prompt = builder.build_prompt(domain)
    assert all(f"S-{c.title}" in prompt for c in domain.children)
    assert "Node type: domain" in prompt
    leaf = _leaf()
    assert leaf.content in builder.build_prompt(leaf)


# ---------------------------------------------------------------- gateway summarizer
def _client(responses):
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        status, body = responses[min(len(calls) - 1, len(responses) - 1)]
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []
    monkeypatch.setattr(builder.time, "sleep", lambda s: recorded.append(s))
    return recorded


def _summarizer(tmp_path, responses, **kw):
    client, calls = _client(responses)
    s = builder.GatewaySummarizer(
        "http://gw", cache_path=tmp_path / "cache.json", client=client, **kw
    )
    return s, calls


def test_summary_is_cached_in_memory_and_on_disk(tmp_path, sleeps):
    s, calls = _summarizer(tmp_path, [(200, {"content": "Order status values."})])
    assert s.summarize(_leaf()) == "Order status values."
    assert s.summarize(_leaf()) == "Order status values."
    assert len(calls) == 1 and s.cache_hits == 1
    assert calls[0]["tier"] == "fast" and calls[0]["caller"] == "tree_builder"

    s2, calls2 = _summarizer(tmp_path, [(500, {})])
    assert s2.summarize(_leaf()) == "Order status values."  # loaded from disk
    assert calls2 == []


def test_rate_limit_waits_then_succeeds(tmp_path, sleeps):
    limited = {"error": {"code": "rate_limited", "details": {"retry_after_s": 2.0}}}
    s, calls = _summarizer(tmp_path, [(429, limited), (200, {"content": "A summary."})])
    assert s.summarize(_leaf()) == "A summary."
    assert len(calls) == 2
    assert sleeps == [2.5]


def test_persistent_failure_falls_back_and_is_not_cached(tmp_path, sleeps):
    s, calls = _summarizer(tmp_path, [(502, {"error": {"code": "gateway_error"}})], max_retries=3)
    out = s.summarize(_leaf())
    assert out == builder.fallback_summary(_leaf())
    assert len(calls) == 3 and s.fallbacks == 1 and s.cache == {}


def test_empty_answer_is_retried_with_cache_bypass(tmp_path, sleeps):
    s, calls = _summarizer(
        tmp_path, [(200, {"content": "   "}), (200, {"content": "Real summary."})]
    )
    assert s.summarize(_leaf()) == "Real summary."
    assert calls[0]["bypass_cache"] is False and calls[1]["bypass_cache"] is True


def test_budget_refusal_does_not_retry(tmp_path, sleeps):
    s, calls = _summarizer(tmp_path, [(429, {"error": {"code": "budget_exceeded"}})])
    s.summarize(_leaf())
    assert len(calls) == 1 and s.fallbacks == 1


def test_join_conditions_survive_yaml_on_key(dd):
    node = _by_path(dd, "data_dictionary/orders/orders/join_rules")
    assert "orders.order_id = order_items.order_id" in node.content
    assert "True" not in node.content
    for n in dd.walk():
        if n.kind == "join_rules":
            assert " = " in n.content, n.path
