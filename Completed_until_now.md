# VeriQuery: Implementation Progress (Week 1, Days 1-4)

Trustworthy Analytics Agent: multi-agent RAG text-to-SQL with guardrails, evaluation and an LLM gateway.
Environment: Windows, Command Prompt, Docker Desktop, Python venv. GNU Make is installed (`winget install ezwinports.make`) and used for all routine commands; the raw commands still work and are listed below.

## Status at a glance

| Day | Scope | Status |
| --- | --- | --- |
| 1 | Repo scaffold, tooling, Postgres + pgvector | Done |
| 2 | Warehouse DDL (Alembic) + synthetic data generator | Done |
| 3 | Planted anomalies + data tests | Done |
| 4 | App schema (SQLAlchemy + Alembic), `agent_rw` / `agent_ro` roles | Done, `pytest -m week1` green |
| 5 | Knowledge sources (data dictionary, metric definitions, analyst notes) | Next |
| 6 | Pydantic schemas, config loader, logging, FastAPI `/health`, Checkpoint 1 | Pending |


## Day 1: Scaffold

**Built**
- Full repo tree from section 2 of the plan: `src/analytics_agent/` (core, db, schemas, data_gen, gateway, rag, tools, agents, guardrails, evaluation, api), plus `configs/`, `data/`, `ui/`, `tests/`. Modules are stubs until their week.
- `pyproject.toml`: dependencies split into core, `agent` (LangGraph, LangChain, sqlglot, Presidio, LiteLLM), `ui` and `dev`. Ruff and pytest configured; markers `week1` to `week5` and `integration` registered.
- `docker-compose.yml`: `pgvector/pgvector:pg16` with a healthcheck. `docker/initdb/01_init.sql` enables the `vector` extension and creates the `warehouse` and `app` schemas.
- `.env.example`, `.gitignore`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml` (lint + non-integration tests), a `Makefile` (now in active use, see "Makefile targets" below).
- Starter configs: `settings.yaml`, `gateway_routing.yaml` (model names still `TBD`), `users.yaml`, and `guardrails/{input,sql_policy,output}.yaml`.

**Verified:** `pip install -e ".[dev,agent,ui]"`, `docker compose up -d --build` and `pytest -q` all ran cleanly.

## Day 2: Warehouse and data

**Built**
- **Alembic** (`alembic.ini`, `src/analytics_agent/db/migrations/`):
  - `env.py` reads `DATABASE_URL` from `.env` (not hard-coded in `alembic.ini`); `target_metadata` is `None` until Day 4.
  - `versions/0001_warehouse_schema.py`: raw-SQL DDL for the six `warehouse` tables, plus four indexes (orders by customer and timestamp, order_items by order, customers by channel). Includes a downgrade.
- **Generator** (`data_gen/generate_warehouse.py`): `generate(seed, n_customers)` builds the data in memory as plain lists (so Day 3 can modify it); `load()` truncates and bulk-loads with `COPY` in FK order.
  - Run: `python -m analytics_agent.data_gen.generate_warehouse` (defaults: seed 42, 20,000 customers).
- **Tests:**
  - `tests/unit/test_generator.py`: determinism, seed sensitivity, internal referential integrity (no DB needed).
  - `tests/integration/test_warehouse_db.py`: row counts, no orphan foreign keys, all 4 regions and 5 channels present.

**Data profile (seed 42)**
- Span: 2024-01-01 to 2025-12-31. Signups end 2025-09-30, so Q3 2025 cohorts have full 90-day windows.
- About 20,000 customers, 288 products (6 categories), about 146,849 orders, about 264,004 order items, 2,924 marketing rows, plus returns.
- Customers fall into three loyalty segments (repeat probability and gap between orders), tuned so volume and repeat rate land near plan.
- Baseline 90-day repeat rate for the Q3 2025 first-order cohort is about 45% overall:

| Channel | Cohort | repeat_90d |
| --- | --- | --- |
| email | 410 | ~0.43 |
| organic | 899 | ~0.47 |
| paid_search | 720 | ~0.41 |
| paid_social | 607 | ~0.47 |
| referral | 296 | ~0.46 |

## Changes and fixes along the way

1. **Lint:** added `ignore = ["E501"]` under `[tool.ruff.lint]` so long data-table lines don't fail ruff.
2. **Alembic setup:** ran `alembic init` into the existing migrations folder and created `versions/` by hand.
3. **Data calibration:** the first segment parameters gave only about 73k orders. I tuned them against the plan's 150k target and a realistic repeat rate (~45%).
4. **Database did not exist:** `alembic upgrade head` failed with `database "analytics" does not exist`. The init script had not run on an existing volume. Fixed with `docker compose down -v`, then `docker compose up -d`. If another Postgres holds port 5432, remap to 5433 in `docker-compose.yml` and `.env`.
5. **`psql` command:** `docker compose exec` takes the service name (`db`); `docker exec` takes the container name (`analytics_db`).
6. **Repeat-rate query bug:** the first version averaged a NULL-able expression, so non-repeaters were ignored and rates looked like ~95%. Fixed with `COALESCE(..., false)`. This is the same class of silent error the critic agent and evaluation harness are meant to catch later.

## Checkpoint 1: progress

| Checkpoint 1 criterion | State |
| --- | --- |
| Everything starts (`docker compose up`) | Met |
| `pytest -m week1` passes | 30 tests green |
| Planted Q3 drop for `paid_social` + `Home & Kitchen` visible by hand | Met (Day 3) |
| `agent_ro` can read approved tables, cannot write or read `email` | Met (Day 4) |


## Makefile targets

Run from the repo root with the venv active.

| Target | What it does |
| --- | --- |
| `make install` | `pip install -e ".[dev,agent,ui]"` |
| `make up` / `make down` | Start (waits until Postgres is healthy) / stop the containers |
| `make migrate` | `alembic upgrade head` |
| `make seed` | Generate data, plant anomalies, write ground truth, load into Postgres |
| `make reset` | Wipe the volume, `up`, `migrate`, `seed` (clean rebuild from scratch) |
| `make test` / `test-unit` / `test-int` / `test-week1` | Full suite / no DB needed / DB-backed only / Week 1 marker |
| `make lint` / `make fmt` | Ruff check + format check / auto-fix |
| `make psql` | psql shell as the `postgres` user |
| `make check` | Run `data/ground_truth/hand_check.sql` against the DB |

Fresh-clone path: `make install`, `make up`, `make migrate`, `make seed`, `make test`.

Notes:
- `make reset` deletes all Postgres data; use it for a clean slate.
- Recipe lines in the Makefile must be indented with tabs, not spaces.
- Equivalent raw commands, if make is unavailable:

```bat
docker compose up -d
alembic upgrade head
python -m analytics_agent.data_gen.plant_anomalies
python -m pytest -q
docker compose exec db psql -U postgres -d analytics
```

## What's next

- **Day 3: Planted anomalies.** Implement `plant_anomalies.py` and write `data/ground_truth/planted_anomalies.json`:
  - True cause: Q3 repeat rate drops for `paid_social` customers who bought `Home & Kitchen`.
  - Red herring: a visible returns spike in `Electronics` that does not affect repeat purchase.
  - Data quirk: one week of duplicated `order_items` rows (tests the critic's double-counting check).
  - Add data tests proving each anomaly exists when queried by hand.
- **Day 4:** app schema as SQLAlchemy models and migrations; create `agent_rw` and `agent_ro` roles (`agent_ro`: SELECT on approved tables only, no `email`/`phone`, `statement_timeout` set).
- **Day 5:** knowledge sources: data dictionary YAMLs, `metric_definitions.yaml`, 8-10 analyst notes including known data quirks (the duplicate week and the NULL-averaging trap are good candidates).
- **Day 6:** Pydantic schemas, config loader, structured logging, FastAPI `/health`, then Checkpoint 1.

## Day 3: Planted anomalies

**Design**
- `generate_warehouse.py` is untouched, so clean data stays reproducible. `plant_anomalies.py` is now the loader entry point: generate, plant, write ground truth, load.
- Each anomaly uses its own seeded RNG (`seed*10+1`, `seed*10+2`), so planting is deterministic and does not perturb the base data.
- Repeat metric definition (reuse it in `metric_definitions.yaml`): a customer "repeated" if they placed any order (any status) within 90 days after their first order. The cohort is customers whose first order falls in the quarter.

**Anomalies**
- **True cause:** in the Q3 2025 cohort, 80% (`DROP_PROB`) of `paid_social` customers whose first order contains a `Home & Kitchen` item lose all repeat orders within 90 days. Their orders, order_items and returns are removed so the data stays consistent. All other segments are untouched.
- **Red herring:** Electronics items from completed orders between Jul 1 and Aug 31, 2025 get extra returns (`SPIKE_PROB` 0.30). No orders are removed, so repeat purchase is unaffected.
- **Data quirk:** every order_item in orders placed 2025-09-08 to 2025-09-14 is duplicated with a new `order_item_id`. Order totals are unchanged, so item-level revenue is about 2x `total_amount + discount_amount` that week. The week does not overlap the Electronics spike window.

**Files**
- `src/analytics_agent/data_gen/plant_anomalies.py`: `plant()`, `repeat_rates()`, `electronics_return_rate()`, `write_ground_truth()`, plus a CLI.
- `data/ground_truth/planted_anomalies.json`: three records (`true_cause`, `red_herring`, `data_quirk`) with parameters and measured before/after values.
- `data/ground_truth/hand_check.sql`: by-hand proof queries (repeat rate by segment, return rate by month, item-vs-order revenue ratio by week).
- `tests/unit/test_plant_anomalies.py`: determinism, target segment drops while every other segment is exactly unchanged, Electronics spike visible, duplicate week has even item counts, referential integrity after planting.
- `tests/integration/test_anomalies_db.py`: the same three anomalies verified with SQL against the loaded database.

**Run**
```bat
python -m analytics_agent.data_gen.plant_anomalies
docker compose exec -T db psql -U postgres -d analytics < data\ground_truth\hand_check.sql
```
Use this instead of the plain generator from now on; the plain run loads clean data with no anomalies.

**Expected values (confirmed in range)**
- `paid_social` + `Home & Kitchen` Q3 repeat rate is about 0.09-0.12 on a cohort of about 200. The other three segments are about 0.40-0.50.
- Electronics return rate is about 8% outside the window and about 30-35% in Jul-Aug. Other categories stay flat.
- Item/order revenue ratio is about 1.0 every week except the week of 2025-09-08, which is about 2.0.

**Fixes along the way**
- Hand-check query 3 first joined `order_items` twice (itself a fan-out); rewritten to aggregate items per order first, then join. The same aggregate-then-join pattern is what the critic's `join_fanout` check will test later.
- The integration `DUP_SQL` was simplified the same way.
- Integration queries use `EXISTS` (never NULL), so the Day 2 NULL-averaging bug cannot recur.

## Day 4: App schema and roles

**Design decisions**
- Embedding dimension comes from `configs/settings.yaml` (`embedding.dim`, env override `EMBEDDING_DIM`), not hard-coded. `core/config.py` has a minimal slice now (`load_settings`, `embedding_dim`, `sql_timeout_ms`); Day 6 extends it into the full loader.
- `users.user_id` is `TEXT` (ids like `analyst_1`). `runs.user_id` has no FK, matching the plan. Users get seeded from `users.yaml` in Week 5 with the permission model.
- `knowledge_chunks.metadata` is mapped to the Python attribute `meta` because `metadata` is reserved on declarative classes. The DB column is still `metadata`.
- No vector index yet. HNSW has a 2000-dim limit, so it is added in Week 2 Day 5 once the embedding model is chosen.
- Migrations are hand-written raw SQL like `0001`. `target_metadata` now points at `Base.metadata`, and a drift test checks the models against the real DB.
- CHECK constraints on `guardrail_events.stage`, `guardrail_events.action` and `approvals.status`. Identity (`GENERATED BY DEFAULT`) primary keys; timestamps are `TIMESTAMPTZ`.

**Built**
- `core/config.py`, `db/models.py` (13 tables in schema `app`), `db/session.py` (`get_rw_engine`, `get_ro_engine`, `rw_session`).
- `versions/0002_app_schema.py`: all 13 tables plus indexes, downgrade included.
- `versions/0003_db_roles.py`:
  - `agent_rw`: full DML on `app` only, default privileges for future tables and sequences, `search_path = app, public`, no warehouse access.
  - `agent_ro`: `SELECT` on `products`, `orders`, `order_items`, `returns`, `marketing_spend`, plus column-level `SELECT` on `customers` excluding `email` and `phone`.
  - `agent_ro` settings: `statement_timeout` from settings (15000 ms), `default_transaction_read_only = on`, `search_path = warehouse` so a bare `FROM orders` works.
  - Passwords come from `AGENT_RW_PASSWORD` / `AGENT_RO_PASSWORD` (dev default: same as role name).
- `env.py` imports `Base` and sets `target_metadata = Base.metadata`.
- `.env.example` gained the two password variables and its ports were aligned to 5433; the real `.env` needs `AGENT_RW_URL` / `AGENT_RO_URL` on the same host:port as `DATABASE_URL`.
- `tests/unit/test_models.py` (13 tables, `meta` mapping, embedding dim from config).
- `tests/integration/test_app_schema_db.py`:
  - models vs DB columns and nullability;
  - vector dimension matches config;
  - `agent_ro` can read approved tables;
  - `agent_ro` is denied `email`, `phone`, `SELECT *` on customers, and the `app` schema;
  - `agent_ro` cannot write;
  - statement timeout is set;
  - `agent_rw` can use `app` but is denied the warehouse.

**Notable behaviour**
- Because of the column-level grant, `SELECT * FROM customers` fails for `agent_ro` by design. The SQL validator (Week 3) must expand or reject `SELECT *` on `customers` and give the generator a clear violation message.

**Run**
```bat
alembic upgrade head
alembic current
python -m pytest -m week1 -q
docker compose exec db psql -U agent_ro -d analytics -c "SELECT customer_id, region FROM customers LIMIT 3;"
docker compose exec db psql -U agent_ro -d analytics -c "SELECT email FROM customers LIMIT 1;"
```
`alembic current` shows `0003 (head)`; the `email` query fails with `permission denied for table customers`.

## Makefile adoption (after Day 4)

- Installed GNU Make on Windows. The first install was not on PATH until all terminals were closed and reopened.
- Extended the Makefile: `up` now uses `--wait`, and `reset`, `seed`, `check`, `psql`, `test-unit`, `test-int` and `test-week1` were added.
- Verified the full rebuild path with `make test-unit` then `make reset` followed by `make test-week1`: all 30 tests pass from a clean volume.


## What's next

- **Day 5: Knowledge sources.**
  - `data/knowledge/data_dictionary/*.yaml`: one per domain (orders, customers, products, returns, marketing) with domain, table, column, description and join rules.
  - `data/knowledge/metric_definitions.yaml`: include the 90-day repeat rate (definition above), return rate, revenue, AOV, with the exact SQL pattern.
  - 8-10 analyst notes in `data/knowledge/analyst_notes/*.md` covering known quirks:
    - the duplicate order_items week (Sep 8-14, 2025);
    - the NULL-averaging trap (use `EXISTS` or `COALESCE`);
    - `customers.email` and `customers.phone` are blocked;
    - `SELECT *` on customers is denied;
    - cohort definition (first-order based);
    - cancelled vs refunded orders;
    - returns link to items, not orders (fan-out risk);
    - Q3 cohorts have full 90-day windows because signups end 2025-09-30.
  - Do not put the planted answer (`paid_social` + `Home & Kitchen`) in the notes; the agent must find it through analysis.
- **Day 6:** Pydantic schemas, full config loader, structured logging, FastAPI `/health`, then Checkpoint 1.
- Later reminders:
  - The LangGraph Postgres checkpointer (Week 3 Day 1) creates its own tables, and `agent_rw` will need grants on them.
  - The vector index is added in Week 2 Day 5.
