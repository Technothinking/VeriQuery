import pytest
from dotenv import load_dotenv

from analytics_agent.rag.tree_index import builder
from analytics_agent.rag.tree_index.navigator import KeywordChooser, TreeNavigator, load_tree

pytestmark = [pytest.mark.week2, pytest.mark.integration]
load_dotenv()


def test_loaded_tree_matches_the_yaml_built_tree():
    for doc, spec in (
        (builder.DICT_DOC, builder.load_dictionary_tree()),
        (builder.METRICS_DOC, builder.load_metrics_tree()),
    ):
        stored = load_tree(doc)
        assert [n.path for n in stored.walk()] == [n.path for n in spec.walk()]
        assert all(n.summary for n in stored.walk())


def test_node_kinds_are_inferred_correctly():
    kinds = [n.kind for n in load_tree(builder.DICT_DOC).walk()]
    counts = {k: kinds.count(k) for k in set(kinds)}
    assert counts == {"root": 1, "domain": 5, "table": 6, "column": 34,
                      "join_rules": 6, "usage_notes": 6}  # fmt: skip
    assert [n.kind for n in load_tree(builder.METRICS_DOC).walk()] == ["root"] + ["metric"] * 6


def test_keyword_navigation_from_the_database():
    nav = TreeNavigator.from_db(KeywordChooser())
    res = nav.navigate("order total amount discount")
    assert res.hits and res.llm_calls == 0
    assert all(h.path.startswith(("data_dictionary", "metrics")) for h in res.hits)
    assert all(h.content for h in res.hits)
