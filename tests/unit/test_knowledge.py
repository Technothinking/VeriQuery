import re

import pytest
import yaml

from analytics_agent.core.config import CONFIG_DIR, PROJECT_ROOT
from analytics_agent.data_gen.generate_warehouse import (
    ACQ_CHANNELS,
    CATALOG,
    ORDER_STATUS,
    REGIONS,
    RETURN_REASONS,
    SALES_CHANNELS,
    TABLES,
)

pytestmark = pytest.mark.week1

KNOWLEDGE = PROJECT_ROOT / "data" / "knowledge"
DICT_FILES = sorted((KNOWLEDGE / "data_dictionary").glob("*.yaml"))
NOTE_FILES = sorted((KNOWLEDGE / "analyst_notes").glob("*.md"))
METRICS_FILE = KNOWLEDGE / "metric_definitions.yaml"
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _tables() -> dict[str, dict]:
    out = {}
    for p in DICT_FILES:
        for t in _load(p)["tables"]:
            out[t["name"]] = t
    return out


def _column(table: str, column: str) -> dict:
    return next(c for c in _tables()[table]["columns"] if c["name"] == column)


def test_dictionary_structure():
    assert len(DICT_FILES) == 5
    for p in DICT_FILES:
        d = _load(p)
        assert d["domain"] and d["description"] and d["tables"], p.name
        for t in d["tables"]:
            assert t["description"] and t["grain"] and t["columns"], t["name"]
            for c in t["columns"]:
                assert c["name"] and c["type"] and c["description"], (t["name"], c)


def test_dictionary_matches_warehouse_tables():
    tables = _tables()
    assert set(tables) == set(TABLES)
    for name, cols in TABLES.items():
        assert [c["name"] for c in tables[name]["columns"]] == cols, name


def test_allowed_values_match_generator():
    expected = {
        ("products", "category"): list(CATALOG),
        ("customers", "region"): REGIONS[0],
        ("orders", "region"): REGIONS[0],
        ("customers", "acquisition_channel"): ACQ_CHANNELS[0],
        ("orders", "channel"): SALES_CHANNELS[0],
        ("orders", "status"): ORDER_STATUS[0],
        ("returns", "reason"): RETURN_REASONS,
    }
    for (table, column), values in expected.items():
        got = _column(table, column)["allowed_values"]
        assert sorted(got) == sorted(values), (table, column)


def test_blocked_columns_match_sql_policy():
    policy = _load(CONFIG_DIR / "guardrails" / "sql_policy.yaml")
    flagged = {
        f"{name}.{c['name']}"
        for name, t in _tables().items()
        for c in t["columns"]
        if c.get("blocked")
    }
    assert flagged == set(policy["blocked_columns"])


def test_metric_definitions_parse():
    metrics = _load(METRICS_FILE)["metrics"]
    assert len(metrics) >= 6
    for m in metrics:
        assert m["id"] and m["sql_pattern"] and m["caveats"], m


def test_analyst_notes_front_matter():
    titles = set()
    for p in NOTE_FILES:
        text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
        match = FRONT.match(text)
        assert match, f"{p.name} has no front matter"
        meta = yaml.safe_load(match.group(1))
        for key in ("title", "topic", "tags", "applies_to"):
            assert meta.get(key), f"{p.name} is missing {key}"
        assert re.search(r"^# ", text[match.end() :], re.M), f"{p.name} has no H1 heading"
        titles.add(meta["title"])
    assert len(titles) == len(NOTE_FILES)


def test_note_count_in_plan_range():
    assert 8 <= len(NOTE_FILES) <= 10


def test_knowledge_does_not_leak_planted_answer():
    for p in [*DICT_FILES, *NOTE_FILES, METRICS_FILE]:
        text = p.read_text(encoding="utf-8").lower()
        assert not ("paid_social" in text and "home & kitchen" in text), p.name
    for p in [*NOTE_FILES, METRICS_FILE]:
        assert "electronics" not in p.read_text(encoding="utf-8").lower(), p.name
