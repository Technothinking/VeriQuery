"""SQL validator node. Stub (Week 3, Day 1); sqlglot rules arrive on Day 4."""

from analytics_agent.schemas.sql import ValidationReport


def sql_validator(state: dict) -> dict:
    return {"validation": ValidationReport(passed=True)}
