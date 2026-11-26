import os

import psycopg
import pytest
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from analytics_agent.core.config import embedding_dim
from analytics_agent.db.models import Base
from analytics_agent.db.session import get_ro_engine, get_rw_engine

pytestmark = [pytest.mark.week1, pytest.mark.integration]
load_dotenv()


@pytest.fixture(scope="module")
def cur():
    dsn = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(dsn) as conn, conn.cursor() as c:
        yield c


def test_models_match_database(cur):
    cur.execute(
        "SELECT table_name, column_name, is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'app'"
    )
    db: dict[str, dict[str, bool]] = {}
    for table, col, nullable in cur.fetchall():
        db.setdefault(table, {})[col] = nullable == "YES"
    assert set(db) == {t.name for t in Base.metadata.tables.values()}
    for table in Base.metadata.tables.values():
        assert {c.name: bool(c.nullable) for c in table.columns} == db[table.name], table.name


def test_embedding_dimension_matches_config(cur):
    for table in ("knowledge_chunks", "memory_items"):
        cur.execute(
            "SELECT atttypmod FROM pg_attribute "
            "WHERE attrelid = %s::regclass AND attname = 'embedding'",
            (f"app.{table}",),
        )
        assert cur.fetchone()[0] == embedding_dim()


def _ro(sql: str):
    with get_ro_engine().connect() as conn:
        return conn.execute(text(sql)).fetchall()


def test_ro_can_read_approved_tables():
    assert _ro("SELECT count(*) FROM warehouse.orders")[0][0] > 0
    assert _ro("SELECT count(*) FROM orders")[0][0] > 0  # search_path = warehouse
    assert len(_ro("SELECT customer_id, region FROM warehouse.customers LIMIT 3")) == 3


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email FROM warehouse.customers LIMIT 1",
        "SELECT phone FROM warehouse.customers LIMIT 1",
        "SELECT * FROM warehouse.customers LIMIT 1",
        "SELECT * FROM app.runs",
    ],
)
def test_ro_cannot_read_pii_or_app_schema(sql):
    with pytest.raises(DBAPIError) as exc:
        _ro(sql)
    assert isinstance(exc.value.orig, psycopg.errors.InsufficientPrivilege)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE warehouse.products SET price = price WHERE false",
        "DELETE FROM warehouse.orders WHERE false",
        "CREATE TABLE warehouse.evil (x int)",
    ],
)
def test_ro_cannot_write(sql):
    with pytest.raises(DBAPIError):
        _ro(sql)


def test_ro_statement_timeout_is_set():
    assert _ro("SHOW statement_timeout")[0][0] in ("15s", "15000ms")


def test_rw_can_use_app_but_not_warehouse():
    with get_rw_engine().connect() as conn:
        conn.execute(text("INSERT INTO app.runs (user_id, question) VALUES ('t', 'smoke test')"))
        assert conn.execute(text("SELECT count(*) FROM app.runs")).scalar() >= 1
        conn.rollback()  # leave no trace
    with pytest.raises(DBAPIError) as exc:
        with get_rw_engine().connect() as conn:
            conn.execute(text("SELECT 1 FROM warehouse.orders LIMIT 1"))
    assert isinstance(exc.value.orig, psycopg.errors.InsufficientPrivilege)
