"""SQL policy checks on the parsed syntax tree (Week 3, Day 4). Pure: no database, no model.

The database grants of agent_ro are the second layer; these rules give the generator a clear
reason and stop queries before they reach Postgres.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from analytics_agent.core.config import SqlPolicy

SCHEMA = "warehouse"

# Looked up by name so that a sqlglot version without one of these classes still works.
_FORBIDDEN_NAMES = (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "Merge",
    "TruncateTable", "Command", "Into", "Lock", "Set", "Copy", "Grant",
)  # fmt: skip
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NAMES if hasattr(exp, n))

# Functions that read files, change settings, sleep, or run SQL passed in as a string.
BLOCKED_FUNCTION_PREFIXES = (
    "pg_", "dblink", "lo_", "query_to_", "table_to_", "schema_to_", "database_to_",
)  # fmt: skip
BLOCKED_FUNCTIONS = {"set_config", "current_setting", "nextval", "setval"}


def _cte_name_visible(table: exp.Table) -> bool:
    """True if this unqualified name refers to a CTE that is in scope at this point."""
    if table.db or table.catalog:
        return False
    name = table.name.lower()
    node: exp.Expression = table
    while node.parent is not None:
        parent = node.parent
        if isinstance(parent, exp.With):
            # Inside a CTE body: only earlier CTEs (and itself, if recursive) are visible.
            index = next(i for i, c in enumerate(parent.expressions) if c is node)
            end = index + 1 if parent.args.get("recursive") else index
            if name in {c.alias.lower() for c in parent.expressions[:end]}:
                return True
        else:
            with_ = parent.args.get("with_") or parent.args.get("with")
            if with_ is not None and with_ is not node:
                if name in {c.alias.lower() for c in with_.expressions}:
                    return True
        node = parent
    return False


def _function_name(func: exp.Func) -> str:
    if isinstance(func, exp.Anonymous):
        return func.name.lower()
    return func.sql_name().lower()


def check_sql(sql: str, policy: SqlPolicy) -> list[str]:
    """Violation ids for one query. An empty list means it passed."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except (SqlglotError, RecursionError):
        return ["parse_error"]
    if not statements:
        return ["parse_error"]
    if len(statements) > 1:
        return ["multiple_statements"]
    root = statements[0]
    if not isinstance(root, exp.Select | exp.Union | exp.Intersect | exp.Except) or any(
        root.find_all(*FORBIDDEN_NODES)
    ):
        return ["write_statement"]

    violations: list[str] = []
    allowed = {t.lower() for t in policy.allowed_tables}
    blocked_tables = {c.split(".")[0].lower() for c in policy.blocked_columns}
    blocked_columns = {c.split(".")[1].lower() for c in policy.blocked_columns}

    # ---- tables
    protected_refs: list[exp.Table] = []  # real references to tables with blocked columns
    for table in root.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            violations.append("table_function")
            continue
        if _cte_name_visible(table):
            continue
        name, schema = table.name.lower(), table.db.lower()
        if table.catalog or schema not in ("", SCHEMA) or name not in allowed:
            violations.append(f"table_not_allowed:{'.'.join(p for p in (schema, name) if p)}")
            continue
        if name in blocked_tables:
            protected_refs.append(table)
    aliases = {t.alias_or_name.lower() for t in protected_refs}

    # ---- blocked columns, including indirect ways of reading them
    for column in root.find_all(exp.Column):
        name = column.name.lower()
        if name in blocked_columns:
            violations.append(f"blocked_column:{name}")
        elif not column.table and name in aliases:  # whole row, e.g. to_jsonb(c)
            violations.append("whole_row_reference")
    for join in root.find_all(exp.Join):
        for ident in join.args.get("using") or []:
            if ident.name.lower() in blocked_columns:
                violations.append(f"blocked_column:{ident.name.lower()}")
    for table in protected_refs:
        alias = table.args.get("alias")
        if alias is not None and alias.columns:  # FROM customers c(a, b, ...) renames email
            violations.append("column_alias_list")

    # ---- SELECT * over a protected table (COUNT(*) is fine)
    for star in root.find_all(exp.Star):
        parent = star.parent
        if isinstance(parent, exp.Count):
            continue
        if isinstance(parent, exp.Column) and parent.table:
            over_protected = parent.table.lower() in aliases
        else:
            select = star.find_ancestor(exp.Select)
            over_protected = any(t.find_ancestor(exp.Select) is select for t in protected_refs)
        if over_protected:
            violations.append("select_star:customers")

    # ---- functions
    for func in root.find_all(exp.Func):
        name = _function_name(func)
        if name in BLOCKED_FUNCTIONS or name.startswith(BLOCKED_FUNCTION_PREFIXES):
            violations.append(f"blocked_function:{name}")

    # ---- cross joins: CROSS JOIN, comma joins, and ON TRUE
    for join in root.find_all(exp.Join):
        if str(join.args.get("method") or "").upper() == "NATURAL":
            violations.append("natural_join")
            continue
        on, using = join.args.get("on"), join.args.get("using")
        is_cross = str(join.args.get("kind") or "").upper() == "CROSS"
        if is_cross or (not using and (on is None or on.find(exp.Column) is None)):
            violations.append("cross_join")

    # ---- LIMIT on the outermost query
    if policy.require_limit:
        limit = root.args.get("limit")
        if limit is None:
            violations.append("missing_limit")
        else:
            value = limit.args.get("expression")
            if not isinstance(value, exp.Literal) or not value.this.isdigit():
                violations.append("invalid_limit")
            elif int(value.this) > policy.default_limit:
                violations.append("limit_too_high")

    return list(dict.fromkeys(violations))  # dedupe, keep order


# ---------------------------------------------------------------- policy vs fixable
POLICY_VIOLATIONS = {
    "write_statement",
    "multiple_statements",
    "whole_row_reference",
    "column_alias_list",
}
POLICY_PREFIXES = ("blocked_column:", "blocked_function:")


def is_policy_violation(violation: str) -> bool:
    """True if the rule is a policy decision: the run ends and the model is not asked to retry.

    Everything else (syntax, LIMIT, cross join, SELECT * on customers, an unknown warehouse
    table, EXPLAIN errors) is a fixable mistake that is fed back to the generator.
    """
    if violation in POLICY_VIOLATIONS or violation.startswith(POLICY_PREFIXES):
        return True
    if violation.startswith("table_not_allowed:"):
        name = violation.split(":", 1)[1]
        schema, _, table = name.rpartition(".")
        if schema:  # app.runs, pg_catalog.x, information_schema.x: out of scope
            return schema != SCHEMA
        return table.startswith("pg_")  # pg_user. A bare unknown name is just a typo.
    return False
