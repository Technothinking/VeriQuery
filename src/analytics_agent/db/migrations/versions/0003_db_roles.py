"""agent_rw / agent_ro roles and grants

Revision ID: 0003
Revises: 0002

Passwords come from AGENT_RW_PASSWORD / AGENT_RO_PASSWORD (dev defaults below).
Keep them free of ':' and quotes: they are embedded in DDL.
"""

import os

from alembic import op

from analytics_agent.core.config import sql_timeout_ms

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _lit(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    rw_pwd = _lit(os.getenv("AGENT_RW_PASSWORD", "agent_rw"))
    ro_pwd = _lit(os.getenv("AGENT_RO_PASSWORD", "agent_ro"))
    timeout = int(sql_timeout_ms())

    statements = [
        """DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_rw') THEN
            CREATE ROLE agent_rw LOGIN;
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_ro') THEN
            CREATE ROLE agent_ro LOGIN;
          END IF;
        END
        $$""",
        f"ALTER ROLE agent_rw WITH LOGIN PASSWORD {rw_pwd}",
        f"ALTER ROLE agent_ro WITH LOGIN PASSWORD {ro_pwd}",
        # ---- agent_rw: app schema only, no warehouse access
        "GRANT USAGE ON SCHEMA app TO agent_rw",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app TO agent_rw",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO agent_rw",
        "ALTER DEFAULT PRIVILEGES IN SCHEMA app "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO agent_rw",
        "ALTER DEFAULT PRIVILEGES IN SCHEMA app GRANT USAGE, SELECT ON SEQUENCES TO agent_rw",
        "ALTER ROLE agent_rw SET search_path = app, public",
        # ---- agent_ro: SELECT on approved warehouse tables, PII columns excluded
        "GRANT USAGE ON SCHEMA warehouse TO agent_ro",
        "GRANT SELECT ON warehouse.products, warehouse.orders, warehouse.order_items, "
        "warehouse.returns, warehouse.marketing_spend TO agent_ro",
        "GRANT SELECT (customer_id, signup_date, region, acquisition_channel) "
        "ON warehouse.customers TO agent_ro",
        f"ALTER ROLE agent_ro SET statement_timeout = {timeout}",
        "ALTER ROLE agent_ro SET default_transaction_read_only = on",
        "ALTER ROLE agent_ro SET search_path = warehouse",
    ]
    for stmt in statements:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in [
        "DROP OWNED BY agent_ro",
        "DROP OWNED BY agent_rw",
        "DROP ROLE IF EXISTS agent_ro",
        "DROP ROLE IF EXISTS agent_rw",
    ]:
        op.execute(stmt)
