"""Runs every sql_pattern in metric_definitions.yaml against the real database as agent_ro."""

import datetime as dt

import pytest
import yaml
from sqlalchemy import text

from analytics_agent.core.config import PROJECT_ROOT
from analytics_agent.db.session import get_ro_engine

pytestmark = [pytest.mark.week1, pytest.mark.integration]

PATH = PROJECT_ROOT / "data" / "knowledge" / "metric_definitions.yaml"
METRICS = yaml.safe_load(PATH.read_text(encoding="utf-8"))["metrics"]
PARAMS = {"start_date": dt.date(2025, 7, 1), "end_date": dt.date(2025, 10, 1)}

# (output column, low, high): loose sanity ranges that do not encode the planted anomalies
RANGES = {
    "repeat_purchase_rate_90d": ("repeat_rate_90d", 0.30, 0.60),
    "return_rate_items": ("return_rate", 0.05, 0.25),
    "net_revenue": ("net_revenue", 1, None),
    "item_revenue_gross": ("item_revenue_gross", 1, None),
    "average_order_value": ("aov", 10, 2000),
    "gross_margin": ("margin_pct", 0.20, 0.60),
}


def test_every_metric_has_required_fields():
    ids = [m["id"] for m in METRICS]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(RANGES)
    for m in METRICS:
        for key in (
            "name",
            "description",
            "unit",
            "tables",
            "parameters",
            "sql_pattern",
            "caveats",
        ):
            assert m.get(key), f"{m['id']} is missing {key}"


@pytest.mark.parametrize("metric", METRICS, ids=lambda m: m["id"])
def test_sql_pattern_runs_and_is_sane(metric):
    with get_ro_engine().connect() as conn:
        rows = conn.execute(text(metric["sql_pattern"]), PARAMS).mappings().all()
    assert len(rows) == 1
    column, low, high = RANGES[metric["id"]]
    value = float(rows[0][column])
    assert value >= low
    if high is not None:
        assert value <= high
