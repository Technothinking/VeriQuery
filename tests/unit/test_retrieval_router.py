from types import SimpleNamespace

import pytest

from analytics_agent.core.errors import GatewayError
from analytics_agent.evaluation import retrieval_eval as ev
from analytics_agent.evaluation.metrics import retrieval as m
from analytics_agent.rag import router as r
from analytics_agent.rag.tree_index import builder
from analytics_agent.rag.vector import chunker

pytestmark = pytest.mark.week2


def T(path, role="leaf", doc="data_dictionary"):
    return {"source": "tree", "doc_id": doc, "path": path, "role": role, "content": "c"}


def V(path, score=0.9):
    return {"source": "vector", "doc_id": path.split("#")[0], "path": path, "role": "leaf",
            "content": "c", "score": score}  # fmt: skip


# ---------------------------------------------------------------- dataset
@pytest.fixture(scope="module")
def cases():
    return ev.load_cases()


def test_dataset_shape(cases):
    assert len(cases) == 30
    assert len({c["id"] for c in cases}) == 30
    counts = {t: sum(c["type"] == t for c in cases) for t in ev.TYPES}
    assert counts == {"definition": 10, "schema": 10, "pitfall": 10}
    assert all(c["gold"] and c["expected_route"] in r.ROUTES for c in cases)


def test_every_gold_source_exists(cases):
    tree_paths = set()
    for root in (builder.load_dictionary_tree(), builder.load_metrics_tree()):
        tree_paths |= {n.path for n in root.walk()}
    note_sources = {c.source for c in chunker.discover_chunks()}
    for c in cases:
        for g in c["gold"]:
            assert g in tree_paths or g in note_sources, (c["id"], g)


def test_rule_classifier_matches_expected_routes(cases):
    clf = r.RuleClassifier()
    wrong = [(c["id"], clf.classify(c["question"]).route) for c in cases
             if clf.classify(c["question"]).route != c["expected_route"]]  # fmt: skip
    assert wrong == []


# ---------------------------------------------------------------- classifier
class FakeClient:
    def __init__(self, content=None, exc=None):
        self.content, self.exc = content, exc

    def chat(self, messages, **kw):
        if self.exc:
            raise self.exc
        return SimpleNamespace(content=self.content)


def test_llm_classifier_parses_and_falls_back():
    ok = r.LLMClassifier(FakeClient('{"route": "tree"}')).classify("anything")
    assert (ok.route, ok.method, ok.llm_calls) == ("tree", "llm", 1)
    junk = r.LLMClassifier(FakeClient("no idea")).classify("How is X defined?")
    assert junk.method == "rules_fallback" and junk.route == "tree" and junk.llm_calls == 1
    down = r.LLMClassifier(FakeClient(exc=GatewayError("down"))).classify("How is X defined?")
    assert down.method == "rules_fallback" and down.llm_calls == 0


# ---------------------------------------------------------------- merge
def test_merge_interleaves_dedupes_and_appends_context():
    tree = [T("d/orders/orders", "context"), T("d/orders/orders/status"), T("d/orders/orders/x")]
    vec = [V("n/a.md#A"), V("n/b.md#B")]
    out = r.merge_hits("both", tree, vec, limit=3)
    assert [h["path"] for h in out] == [
        "d/orders/orders/status", "n/a.md#A", "d/orders/orders/x", "d/orders/orders",
    ]  # fmt: skip
    assert out[-1]["role"] == "context"


def test_merge_single_routes_and_limit():
    tree = [T("t1"), T("t2")]
    vec = [V("v#1"), V("v#2"), V("v#3")]
    assert [h["path"] for h in r.merge_hits("tree", tree, vec)] == ["t1", "t2"]
    assert [h["path"] for h in r.merge_hits("vector", tree, vec, limit=2)] == ["v#1", "v#2"]
    dup = r.merge_hits("both", [T("same")], [V("same")])
    assert [h["path"] for h in dup] == ["same"]
    with pytest.raises(ValueError):
        r.merge_hits("nope", [], [])


def test_context_dropped_when_its_leaf_is_cut():
    tree = [T("d/t", "context"), T("d/t/a")]
    out = r.merge_hits("both", tree, [V("v#1"), V("v#2")], limit=1)
    assert [h["path"] for h in out] == ["v#1"] or out[0]["path"] == "d/t/a"
    assert all(h["path"] != "d/t" for h in out if out[0]["path"] != "d/t/a")


class FakeNav:
    def __init__(self):
        self.calls = 0

    def navigate(self, q, run_id=None):
        self.calls += 1
        return SimpleNamespace(to_dicts=lambda: [T("d/t/a")], llm_calls=2)


class FakeVec:
    def __init__(self):
        self.calls = 0

    def search(self, q, k=5, run_id=None):
        self.calls += 1
        return [SimpleNamespace(to_dict=lambda: V("n/a.md#A"))]


def test_router_only_calls_needed_sources():
    nav, vec = FakeNav(), FakeVec()
    router = r.RetrievalRouter(nav, vec)
    res = router.retrieve("How is the metric defined?")
    assert res.route == "tree" and nav.calls == 1 and vec.calls == 0 and res.llm_calls == 2
    res = router.retrieve("Why is my number wrong?")
    assert res.route == "vector" and vec.calls == 1 and nav.calls == 1
    res = router.retrieve("anything", route="both")
    assert res.route == "both" and res.route_method == "forced" and len(res.hits) == 2


# ---------------------------------------------------------------- metrics and eval
def test_metrics():
    paths = ["a/x", "b/y#sec", "c/z"]
    assert m.recall_at_k(paths, ["b/y", "q"], 3) == 0.5
    assert m.recall_at_k(paths, ["c/z"], 2) == 0.0
    assert m.hit_at_k(paths, ["c/z"], 3) and not m.hit_at_k(paths, ["zz"], 3)
    assert m.reciprocal_rank(paths, ["b/y"]) == 0.5 and m.reciprocal_rank(paths, ["zz"]) == 0.0
    assert m.ranked_paths([T("p", "context"), T("q")]) == ["q"]
    hits = [T("d/x"), T("metrics/net_revenue", doc="metrics")]
    assert m.metric_exact(hits, ["metrics/net_revenue"])
    assert not m.metric_exact(hits, ["metrics/gross_margin"])


def test_evaluate_with_fake_gather():
    cases = [
        {"id": "a", "type": "definition", "question": "How is X defined?",
         "gold": ["metrics/net_revenue"], "expected_route": "tree"},
        {"id": "b", "type": "pitfall", "question": "Why is it wrong?",
         "gold": ["analyst_notes/n.md"], "expected_route": "vector"},
    ]  # fmt: skip

    def gather(q):
        return [T("metrics/net_revenue", doc="metrics")], [V("analyst_notes/n.md#S")]

    res = ev.evaluate(cases, gather)
    s = res["summary"]
    assert s["modes"]["router"]["recall@3"] == 1.0
    assert s["modes"]["tree"]["recall@3"] == 0.5 and s["modes"]["vector"]["recall@3"] == 0.5
    assert s["route_accuracy"] == 1.0 and s["metric_exact_tree"] == "1/1"


def test_tree_leaves_alternate_between_docs():
    tree = [T("d1"), T("d2"), T("d3"), T("m1", doc="metrics")]
    out = r.merge_hits("tree", tree, [])
    assert [h["path"] for h in out] == ["d1", "m1", "d2", "d3"]
