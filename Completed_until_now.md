# VeriQuery: Implementation Progress (Week 1, Days 1-6; Week 2, Days 1-6; Week 3, Days 1-6)

Trustworthy Analytics Agent: multi-agent RAG text-to-SQL with guardrails, evaluation and an LLM gateway.
Environment: Windows, Command Prompt, Docker Desktop, Python venv. GNU Make is installed (`winget install ezwinports.make`) and used for all routine commands; the raw commands still work and are listed below.

## Status at a glance

| Day | Scope | Status |
| --- | --- | --- |
| 1 | Repo scaffold, tooling, Postgres + pgvector | Done |
| 2 | Warehouse DDL (Alembic) + synthetic data generator | Done |
| 3 | Planted anomalies + data tests | Done |
| 4 | App schema (SQLAlchemy + Alembic), `agent_rw` / `agent_ro` roles | Done, `pytest -m week1` green |
| 5 | Knowledge sources (data dictionary, metric definitions, analyst notes) | Done, 45 `week1` tests green |
| 6 | Pydantic schemas, config loader, logging, FastAPI `/health`, Checkpoint 1 | Done, 80 `week1` tests green |
| W2 D1 | Gateway core (chat endpoint, LiteLLM adapter, usage logging) | Done |
| W2 D2 | Gateway controls (fallback, budget, rate limit, cache) | Done, 31 `week2` tests green |
| W2 D3 | Tree index builder | Done, 65 nodes stored, 46 `week2` tests green |
| W2 D4 | Tree navigator + gateway client | Done, 69 `week2` tests green, `week1` still 80 |
| W2 D5 | Vector RAG (gateway embeddings, chunker, ingest, store) | Done, 95 `week2` tests green, `week1` still 80 |
| W2 D6 | Retrieval router + retrieval eval, Checkpoint 2 | Done, 106 `week2` tests green, `week1` still 80 |
| W3 D1 | Graph skeleton, Postgres checkpointer, run tracking | Done |
| W3 D2 | Intake and planner (simple path) | Done, 21 `week3` tests green, `week1` and `week2` green |
| W3 D3 | Retrieval wiring and SQL generator | Done |
| W3 D4 | SQL validator and EXPLAIN cost | Done |
| W3 D5 | Executor, self-correction loop, policy refusals, query audit log | Done |
| W3 D6 | Critic and synthesizer v1, Checkpoint 3 | Done, Checkpoint 3 passed |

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


## Day 5: Knowledge sources

**Design decisions**
- The knowledge base is hand-written from the schema, the generator logic and the quirks found on Days 2-4. It is not generated from the database. It is what the RAG layer retrieves from Week 2 on.
- All dictionary files share one structure (`domain` → `tables` → `columns`, plus `join_rules` and `usage_notes`) so the Week 2 Day 3 tree builder can walk them as domain → table → column.
- PII columns carry `blocked: true`. The Week 5 SQL guard can read the flag, and a test keeps it equal to `blocked_columns` in `sql_policy.yaml`.
- The planted answer (`paid_social` + `Home & Kitchen`) and the Electronics return spike appear nowhere in the knowledge files. A test enforces this. The agent has to find them through analysis.
- The only planted quirk that is documented is the duplicate `order_items` week, with exact dates, because the plan treats it as known data knowledge.
- `past_analyses/` stays empty. The plan only fills it from Week 4 memory onward.

**Built**
- `data/knowledge/data_dictionary/`: five YAMLs covering all six warehouse tables.
  - `customers.yaml`: blocked `email` / `phone`, the `signup_date` vs first-order warning, and the `acquisition_channel` vs `orders.channel` distinction.
  - `products.yaml`: category and subcategory lists, quoting of `'Home & Kitchen'`, `unit_price` vs `price`.
  - `orders.yaml`: `orders` and `order_items`, with the main fan-out warning (aggregate items per order before joining).
  - `returns.yaml`: returns link to items rather than orders, the LEFT JOIN direction, and the NULL-averaging warning.
  - `marketing.yaml`: the many-to-many warning against `customers`, ratio-of-sums rules, and no CAC after September 2025.
- `data/knowledge/metric_definitions.yaml`: six metrics, each with a description, parameters (`:start_date`, `:end_date`, half-open range), a tested SQL pattern, a breakdown hint and caveats: `repeat_purchase_rate_90d`, `return_rate_items`, `net_revenue`, `item_revenue_gross`, `average_order_value`, `gross_margin`.
- `data/knowledge/analyst_notes/`: nine notes, each with front matter (`title`, `topic`, `tags`, `applies_to`), one topic per note and `##` sections ready for chunking.
  - `duplicate_order_items_week.md`: the 2025-09-08 to 09-14 duplication, affected and unaffected metrics, detection ratio, and the halving fix (not DISTINCT).
  - `null_averaging_trap.md`: wrong vs right patterns, including the real ~95% repeat-rate bug from Day 2.
  - `blocked_pii_columns.md`: blocked columns, `SELECT *` on `customers`, and what to do when contact details are requested.
  - `cohort_definition_first_order.md`: first-order cohorts, and the EXISTS category flag so segments add up to the cohort.
  - `order_status_handling.md`: default status filter per metric, and return behaviour by status.
  - `returns_item_level_fanout.md`: item-level patterns and the self-check (numerator at most the denominator).
  - `q3_cohort_data_maturity.md`: first orders must be before 2025-10-03 for a full 90-day window, signups stop at 2025-09-30, and Q4 2025 cohort rates and new-customer counts are not real signals.
  - `order_vs_item_level_revenue.md`: net vs gross, a reconciliation control query, and typical mismatches.
  - `read_only_role_and_search_path.md`: what `agent_ro` can touch, limits, and how to read each class of SQL error.
- **Tests:**
  - `tests/integration/test_metric_sql.py`: runs every metric `sql_pattern` as `agent_ro` against the real database and checks loose sanity ranges that do not encode the planted values.
  - `tests/unit/test_knowledge.py`: dictionary structure, table and column lists vs the generator's `TABLES`, allowed values vs the generator's constants, blocked flags vs `sql_policy.yaml`, metric file structure, note front matter and unique titles, 8-10 notes, and no leakage of the planted answer.

**Checks run against the database (all matched)**
- Row counts of `orders` and `order_items` close to the estimates in the dictionary. `returns` rows equal distinct returned items (at most one return per item), and `marketing_spend` has 2,924 rows over 4 channels.
- Return share by order status: about 90% refunded, about 0% cancelled, a little above 5% completed.
- Q3 2025 repeat-rate metric through `agent_ro`: cohort 2,932, `repeat_rate_90d` 0.4216. The overall figure sits below the Day 2 baseline of about 0.45 because the planted drop pulls it down.
- First orders appear in all three statuses. A large share of first orders contain more than one category. Some orders have more than one returned item. Cancelled orders keep real amounts.
- Item-level vs order-level value reconciles for every order outside the duplicate week, and mismatches for every order inside it.
- Last first order is around 2025-10-10, with a small Q4 2025 cohort.

**Fixes along the way**
- `customers.yaml`: my first usage note said some customers may never order. Wrong, because every customer's first order falls within 10 days of signup, before the data ends. Replaced with "Every customer has at least one order."
- Analyst note 1 recommends weighting the duplicated week's lines by 0.5, not `SELECT DISTINCT`. The generator can put the same product on two lines of one order, so DISTINCT would merge legitimate lines. The duplication is exact, so halving is correct.

**Notable behaviour**
- Three metrics are intentionally defined on different bases: revenue-type metrics use completed orders only, the return rate uses all statuses, and the repeat rate counts any order status. Every caveat says so, and the agent must state its filter in each answer. This feeds the Week 5 output guard.
- Segments built from a category flag must add up to the cohort size. The Week 4 aggregator can use this as a consistency check on sub-agent findings.

**Run**
```bat
python -m pytest tests/unit/test_knowledge.py -q
python -m pytest tests/integration/test_metric_sql.py -q
make fmt
make lint
make test-week1
```
`test_knowledge.py` shows 8 passed, `test_metric_sql.py` shows 7 passed, and `make test-week1` shows 45 passed (30 from Days 1-4, plus 7, plus 8).

## Day 6: Schemas, config, logging, API

**Design decisions**
- Schemas follow section 5 of the plan exactly. One addition: `FinalAnswer.confidence` is bounded 0 to 1, matching the `min_confidence` threshold scale. `schemas/guardrails.py` uses the same `Literal` values as the CHECK constraints in migration 0002, and a test enforces that.
- `AgentState` is a `TypedDict` with `operator.add` reducers on the four list fields (`sql_candidates`, `results`, `findings`, `guardrail_events`). `state.py` deliberately has no `from __future__ import annotations`, so LangGraph can read the `Annotated` reducers.
- `core/config.py`: the Day 4 helpers (`load_settings`, `embedding_dim`, `sql_timeout_ms`) are unchanged, because migrations and `models.py` import them. New code uses `get_settings()`, a validated typed `Settings` covering `settings.yaml`, `gateway_routing.yaml`, `users.yaml`, the three guardrail YAMLs and the environment. `reload_settings()` clears the caches.
- `python-dotenv` is now a declared dependency (it was already imported).
- Errors (`core/errors.py`) carry a stable `code` and an HTTP status, and the API maps any `AgentError` to a JSON response. Logging is structlog with JSON or console output and run-context binding. IDs are UUID4 strings.
- FastAPI uses a `create_app()` factory. `/health` returns 200 with `database: up`, or 503 with `status: degraded` when the app database is unreachable.

**Built**
- `schemas/{plan,sql,answer,guardrails,state,eval,gateway,api}.py`
- `core/{config,logging,ids,errors}.py`
- `api/{main,deps}.py`, `api/routes/health.py`
- `db/session.py`: 3-second connect timeout on both engines (`DB_CONNECT_TIMEOUT_S` to override)
- Tests: `test_schemas.py` (10), `test_config.py` (10), `test_core.py` (7), `test_api_health.py` (4), `test_session.py` (2), `test_api_health_db.py` (2, integration)

**Fixes along the way**
- With the database container stopped, `/health` hung instead of returning 503. The engines had no connect timeout, so the OS default (20s or more on Windows) applied. Both engines now use a 3-second timeout, and a unit test checks that an unreachable database fails fast.

**Run**
```bat
make test-week1
uvicorn analytics_agent.api.main:app --port 8000
curl -i http://localhost:8000/health
```

## Checkpoint 1: passed

| Criterion | State |
| --- | --- |
| `make up` starts everything (Postgres + pgvector; later services arrive in their weeks) | Met |
| `pytest -m week1` passes | 80 tests green |
| Planted Q3 drop for `paid_social` + `Home & Kitchen` visible by hand (`make check`) | Met |
| `agent_ro` reads approved tables, cannot write, cannot read `email` | Met |

## What's next

- **Week 2, Day 1: Gateway core.** FastAPI gateway with one chat endpoint, a LiteLLM provider adapter, and logging of tokens, cost and latency to `gateway_usage`. This is where the `TBD` model names in `gateway_routing.yaml` and `settings.yaml` (embedding model) get real values.
- Carried over:
  - The LangGraph Postgres checkpointer (Week 3, Day 1) creates its own tables, and `agent_rw` will need grants on them.
  - The vector index is added in Week 2, Day 5.
  - The tree builder (Day 3) reads the data dictionary YAMLs as they are.
  - The vector ingest (Day 5) chunks the analyst notes by heading and keeps the front matter as chunk metadata.
  - The retrieval eval (Day 6) can use note topics and `applies_to` as gold sources.


---

# Week 2: Gateway and retrieval (Days 1-2)

## Status at a glance (Week 2)

| Day | Scope | Status |
| --- | --- | --- |
| 1 | Gateway core: FastAPI chat endpoint, LiteLLM adapter, usage logging | Done |
| 2 | Gateway controls: fallback, per-run budget, rate limit, exact-match cache | Done, 31 `week2` tests green, `week1` still 80 |
| 3 | Tree index builder | Next |
| 4 | Tree navigator | Pending |
| 5 | Vector RAG | Pending |
| 6 | Retrieval router + retrieval eval | Pending |

## Week 2, Day 1: Gateway core

**Design decisions**
- Every model call in the project goes through the gateway. Only `gateway/providers.py` talks to a provider (via LiteLLM, imported lazily so unit tests run without it). Only the gateway holds provider keys (`GEMINI_API_KEY` in `.env`).
- The gateway is a separate FastAPI app (`gateway/app.py`, port 8001), independent of the main API on port 8000.
- Endpoints are plain `def` so FastAPI runs them in worker threads (LiteLLM and SQLAlchemy are synchronous).
- Usage logging is best-effort: a failed insert into `app.gateway_usage` logs a warning and never fails the user's request.
- Model names are real values now. Free-tier Gemini only, so `configs/gateway_routing.yaml` uses the model ids available to my key (checked with `scripts/list_models.py`, which prints every `gemini/<id>` the key can call).
- Small addition to the plan's file list: `gateway/usage.py` (DB logging and the usage report), kept out of `app.py` so it is testable on its own.

**Built**
- `gateway/providers.py`: `complete()` calls LiteLLM and returns a `ProviderResult` (content, tokens in/out, cost). Cost comes from LiteLLM's price table and falls back to 0.0 for unknown models. Retries are disabled (`num_retries=0`) because retry and fallback are the gateway's job.
- `gateway/usage.py`: `log_usage()`, `get_usage()` (totals, per-tier breakdown, recent rows, optional `run_id` filter), `parse_run_id()` (a non-UUID `run_id` is rejected with 400 before any tokens are spent).
- `gateway/router.py`, `gateway/app.py`: `POST /gateway/v1/chat`, `GET /gateway/v1/usage`, `GET /health`. `AgentError` is mapped to JSON like in the main API.
- `schemas/gateway.py`: added `UsageRow`, `UsageTotals`, `UsageResponse`.
- `Makefile`: `make gateway` (starts the gateway on 8001) and `make test-week2`.
- `scripts/list_models.py`: one-off helper to list the models a Gemini key can use.

## Week 2, Day 2: Gateway controls

**Request flow in `router.chat`**
1. Validate `run_id`, resolve the tier config (a `TBD` primary model raises `config_error`).
2. Exact-match cache lookup. A hit returns immediately, logs a row with `cache_hit = true`, 0 tokens and cost 0, and is served even if the run budget is exhausted.
3. Budget check (only when a `run_id` is given).
4. For each candidate model (primary, then fallback): take a rate-limit slot, call the provider, log one `gateway_usage` row per attempt (failed attempts carry the error text). The first success is returned with `fallback_used` set when it was not the primary.
5. If every model was tried and failed: `502 gateway_error`.
6. If every model is over its local rate limit: wait up to `GATEWAY_RATE_WAIT_S` (default 10 s) if a slot frees up in that time, otherwise `429 rate_limited` with `retry_after_s`.
7. Successful results are written to the cache when allowed.

**Controls**
- **Fallback:** any provider exception or timeout on the primary retries on the tier's fallback model. Per-tier `timeout_s` is passed to LiteLLM.
- **Per-run budget** (`gateway/budget.py`): per run and per tier, in USD (`per_run_budget_usd`) and in tokens (`per_run_max_tokens`, input + output). The token cap exists because some models report cost 0. Spend is read from `app.gateway_usage` via `usage.run_spend()`, so it survives restarts. The check runs before the call, so a run can overshoot by one call. It fails open if the usage table is unreachable. Calls without a `run_id` are not budgeted. Over budget returns `429 budget_exceeded` with the spend in `details`.
- **Rate limit** (`gateway/ratelimit.py`, small addition to the plan's tree): in-memory sliding 60-second window per model key, limit from the tier's `rpm`. A limited primary is skipped in favour of the fallback.
- **Exact-match cache** (`gateway/cache.py`): in-memory per gateway process, TTL and LRU. Used only when the tier has `cache: true`, temperature is 0, the request does not set `bypass_cache`, and `GATEWAY_CACHE_ENABLED` is not false. The key hashes tier, primary model, messages, temperature and max_tokens, so changing a tier's model invalidates old entries. `GET /gateway/v1/cache` shows stats, `POST /gateway/v1/cache/clear` empties it (both are for the Week 6 cache ablation).

**Config changes**
- `GatewayTierConfig` gained optional `per_run_max_tokens` (default 300000), `timeout_s` (default 60) and `rpm` (default none). New `RateLimitedError` (`rate_limited`, 429) in `core/errors.py`. `ChatRequest` gained `bypass_cache`.
- Current `configs/gateway_routing.yaml` (free-tier Gemini/Gemma ids):

| Tier | Primary | Fallback | Budget USD | timeout s | rpm | cache |
| --- | --- | --- | --- | --- | --- | --- |
| fast | gemini-3.5-flash-lite | gemini-3.8-flash | 0.05 | 20 | 15 | true |
| strong | gemini-3.8-flash | gemini-4-hydrogen | 0.50 | 60 | 10 | true |
| judge | gemma-4-31b-it | gemini-4-hydrogen | 1.00 | 90 | 10 | false |

The `rpm` values are guesses; tune them to the real free-tier limits.

**Environment variables (all optional):** `GATEWAY_TIMEOUT_S` (default for the adapter when no tier timeout is passed; the router always passes the tier's), `GATEWAY_RATE_WAIT_S`, `GATEWAY_CACHE_ENABLED`, `GATEWAY_CACHE_MAX`, `GATEWAY_CACHE_TTL_S`.

**Tests**
- `tests/conftest.py`: autouse fixture that clears the cache and limiter before every test (they are module-level singletons).
- `tests/unit/test_gateway_core.py` (10): chat success and usage logging, provider failure, unconfigured model, invalid `run_id`, invalid tier, usage route, health, adapter mapping and cost fallback.
- `tests/unit/test_gateway_controls.py` (17): fallback, both-fail, cache hit and four cases where the cache must not be used, cost and token budget, budget skipped without `run_id`, cache served despite exhausted budget, rate limit falling over then rejecting, cache admin endpoints, cache TTL and LRU, cache key sensitivity, sliding-window limiter.
- `tests/integration/test_gateway_usage_db.py` (2) and `test_gateway_budget_db.py` (2): usage aggregation, the endpoint writing a real row, `run_spend` summing per tier, a budget blocking only the exhausted tier.
- Totals: `week2` 31 tests (27 unit + 4 integration), `week1` still 80.

**Run**
```bat
make fmt
make lint
make test-week2
make test-week1
make gateway
curl -X POST http://localhost:8001/gateway/v1/chat -H "Content-Type: application/json" -d "{\"tier\":\"fast\",\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the single word: pong\"}],\"caller\":\"smoke\"}"
curl http://localhost:8001/gateway/v1/usage
curl http://localhost:8001/gateway/v1/cache
```
The same call twice shows `cache_hit: true` the second time.

**Fixes and findings along the way**
1. **Budget of 0.00 rejected:** I first set `per_run_budget_usd: 0.00` because the free tier costs nothing, and `get_settings()` failed validation (`Field(gt=0)`, also asserted by a test). Budgets stay positive: LiteLLM prices calls at list rates, so the budget still works as a runaway guard.
2. **Test bug:** the success-path test read `logged[0]["error"]`, but the router does not pass `error` on success. Changed to `.get("error")`.
3. **Judge tier 503:** `gemma-4-31b-it` returned `503 UNAVAILABLE` (high demand), with or without a system message, so it was provider capacity and not a system-prompt rejection. The Day 2 fallback absorbs it: the call retries on `gemini-4-hydrogen` and both attempts are logged.
4. **Day 1 test updated:** a failing primary now also tries the fallback, so the failure test expects two logged attempts instead of one.
5. **Cache and test isolation:** the cache and limiter are singletons, so identical bodies across tests would have produced cache hits. The autouse fixture in `tests/conftest.py` fixes it.

**Notable behaviour**
- A reasoning model spends hidden thinking tokens as output: a one-word answer on the `strong` tier reported 99 output tokens and about 4 s latency. Cost and token numbers in later ablations include that.
- Cost is LiteLLM's list-price estimate, not a bill.
- Cache, limiter and their counters live in process memory and reset on a gateway restart. Restart the gateway after code or config changes (no auto-reload).


## Week 2, Day 3: Tree index builder (done)

- `rag/tree_index/models.py` (`TreeNodeSpec`) and `rag/tree_index/builder.py`. Two trees in `app.tree_nodes`: `data_dictionary` (root, domain, table, then column / join_rules / usage_notes) and `metrics` (root, metric). 65 nodes: 58 + 7.
- Summaries are written bottom-up through the gateway `fast` tier. A local cache (`data/generated/tree_summaries.json`) plus retry on 429/502 makes reruns cheap, and `--no-llm` gives deterministic summaries. The old tree is replaced only after all summaries succeed.
- Make targets: `make tree`, `make tree-offline`, `make tree-show`.
- Bug found: PyYAML (YAML 1.1) parses an unquoted `on:` key as boolean `True`, so `jr["on"]` raised KeyError. `_join_condition` handles it, with a regression test.
- Result: 65 LLM summaries, 0 fallbacks, `week1` 80 and `week2` 46 green.

---

## Week 2, Day 4: Tree navigator (done)

**Design decisions**
- The navigator is a LangChain Runnable. It starts at a root, asks a chooser which children are relevant, descends up to a depth cap, and returns the reached nodes with their path as provenance. No embeddings: the model reads the summaries the Day 3 builder wrote.
- The chooser is pluggable (`Chooser` protocol), so the navigation logic is tested without the DB or an LLM. `LLMChooser` asks the gateway `fast` tier for `{"select": [numbers]}` over the numbered children (title and summary). `KeywordChooser` scores lexical overlap between the question and each child's title (weight 2) and summary, and is the fallback.
- A node with exactly one child is descended without an LLM call. Four of the five domains have a single table, so this saves calls.
- Branch limits per node kind: root 2, domain 3, table 6. Depth cap defaults to 4, and a per-question cap of 20 LLM calls switches to the keyword chooser once exhausted (`keyword_budget`). Retrieval degrades to keyword matching and never fails outright.
- An unparsable model answer or a gateway error falls back to the keyword chooser (`keyword_fallback`). An empty selection `{"select": []}` is respected and prunes the branch.
- Hits carry `role`: `leaf` for selected nodes, `context` for the parent table of a selected column, join-rules or usage-notes leaf (grain and description matter for SQL generation). Each hit has a `trail` (root to node) and the `path` as provenance, and `to_dict()` gives the shape for `AgentState.retrieved_context`.
- `app.tree_nodes` has no `kind` column, so `load_tree()` infers kinds from level, path and shape. The navigator can be built from the stored trees (`TreeNavigator.from_db`) or from in-memory trees (tests).
- `langchain_core` is imported lazily inside `as_runnable()`, because CI installs only the `dev` extra.
- New `gateway/client.py` (small addition to the plan's tree, like `usage.py` and `ratelimit.py`): the shared HTTP client for every in-project LLM call. It waits on 429 `rate_limited`, backs off on 502, retries an empty answer once with the gateway cache bypassed, and raises `BudgetExceededError`, `ConfigError`, `InputRejected` or `GatewayError`. Week 3's nodes will reuse it.

**Built**
- `gateway/client.py`: `GatewayClient.chat(messages, tier, caller, run_id, ...) -> ChatResponse`.
- `rag/tree_index/models.py`: added `TreeHit`, `NavigationStep`, `NavigationResult` (`TreeNodeSpec` and `PARENT_KINDS` unchanged).
- `rag/tree_index/navigator.py`: `load_tree`, `KeywordChooser`, `LLMChooser`, `TreeNavigator` (`navigate`, `as_runnable`, `from_db`), and a CLI.
- Tests (23 new):
  - `tests/unit/test_gateway_client.py` (5): success, 429 wait then success, budget exceeded without retry, persistent 502 raising, empty answer retried with cache bypass.
  - `tests/unit/test_tree_navigator.py` (15): descent with provenance and table context, single-child auto-descent, depth cap, empty selection pruning, LLM-call budget fallback, keyword chooser on domains and metrics, LLM chooser prompt and parsing (fences, limit, out-of-range numbers), fallback on unparsable answer and gateway error, `_parse_selection`, Runnable `invoke` and `batch`, unknown `doc_id`.
  - `tests/integration/test_tree_navigator_db.py` (3): stored trees match the YAML-built trees with all summaries present, inferred node kinds (1 root, 5 domains, 6 tables, 34 columns, 6 join_rules, 6 usage_notes; metrics: 1 root and 6 metrics), keyword navigation from the database.
- Totals: `week2` 69 tests (46 + 23), `week1` still 80.

**Run**
```bat
make fmt
make lint
make test-week2
make test-week1
make gateway
python -m analytics_agent.rag.tree_index.navigator "How is the 90-day repeat purchase rate defined?"
python -m analytics_agent.rag.tree_index.navigator "Why does summing total_amount double count after joining order_items?"
python -m analytics_agent.rag.tree_index.navigator "Can I get customer email addresses?" --content
python -m analytics_agent.rag.tree_index.navigator "..." --keyword
```
Options: `--doc data_dictionary|metrics`, `--keyword` (no LLM), `--content` (print full node content), `--max-depth N`. The CLI prints the navigation steps with their method, then the hits.

**Verified live (LLM mode)**
- The repeat-rate definition question lands on `metrics/repeat_purchase_rate_90d`.
- The `total_amount` double-count question reaches the `orders` table (as context) plus its join-rules or usage-notes leaf.
- The email question reaches `customers.email` (flagged BLOCKED) with the `customers` table as context.
- Step methods are `llm` or `auto`, with no fallbacks, and call counts stay low.

**Notable behaviour**
- Retrieval quality depends on the Day 3 summaries, because the model chooses branches from summaries alone. If Day 6's retrieval eval shows misses, improving the summary prompt (bump `PROMPT_VERSION` in `builder.py`) is the first lever.
- Each question costs roughly 2 to 6 `fast`-tier calls. With the free-tier `rpm` limits, the 30-question retrieval eval in Day 6 will take a few minutes unless the gateway cache already holds the answers.
- The gateway cache and rate limiter live in the gateway process memory, so they reset on restart.
- `builder.py`'s `GatewaySummarizer` still has its own retry logic. It could be switched to `GatewayClient` later, but its tests monkeypatch `builder.time.sleep`, so it was left alone.

## Week 2, Day 5: Vector RAG (done)

**Design decisions**
- Embeddings go through the gateway, like every other model call. New route `POST /gateway/v1/embeddings` (`gateway/embeddings.py`). Usage rows are logged to `gateway_usage` with tier label `embed`, so cost and latency of embeddings show up in the same report as chat calls. The route has a local rpm limit (`embedding.rpm`), splits large inputs into provider batches (`embedding.batch_size`) and fails with a clear `gateway_error` if the model returns a different dimension than `embedding.dim`.
- The embedding model is a config value, not code. `configs/settings.yaml` `embedding:` now has `model`, `dim` (768, must equal the `VECTOR(768)` columns), `rpm`, `batch_size` and `send_dimensions`. `scripts/list_embedding_models.py` lists the models the Gemini key can use for embedding. `providers.embed()` calls `litellm.embedding` with `dimensions=768`, so a model with a larger native size is truncated to fit the column.
- Embeddings are cached on disk (`data/generated/embeddings_cache.json`, key = model + dim + text). Re-ingesting unchanged notes costs 0 embedding calls, and the Day 6 retrieval eval can re-run without spending free-tier quota on query embeddings.
- Chunking is by `##` heading, one chunk per section (long sections split on blank lines at 1800 chars). The front matter (`title`, `topic`, `tags`, `applies_to`) is copied into every chunk's `metadata`, so retrieval can filter on it. The embedded text is `"<Title> > <Section>\n\n<body>"`, so the heading context is part of the vector. The stored `content` is the body only. Files without front matter (future `past_analyses/`) are handled, with `topic = past_analysis`.
- Ingest is a scoped replace in one transaction: all chunks whose `source` starts with `analyst_notes/` or `past_analyses/` are deleted and re-inserted. Embeddings are computed first, so a gateway failure never leaves the table empty.
- Retrieval is cosine search (`<=>`) with metadata filters: `topic`, `kind`, `tags` (any match), `applies_to` (any match), `source_prefix`. `VectorHit.to_dict()` uses the same keys as `TreeHit.to_dict()` (`source`, `doc_id`, `path`, `title`, `kind`, `role`, `summary`, `content`, `trail`) plus `score` and `topic`, so Day 6's router can merge both kinds into `retrieved_context`.
- Migration `0004` adds the vector indexes that Day 4 postponed: HNSW with `vector_cosine_ops` on `knowledge_chunks.embedding` and `memory_items.embedding`, and a GIN index on `knowledge_chunks.metadata`.

**Built**
- `gateway/embeddings.py`, `gateway/providers.py` (`embed`, `EmbedResult`), `gateway/app.py` (new route), `gateway/client.py` (`GatewayClient.embed`, waits on 429, no retry on config or validation errors), `schemas/gateway.py` (`EmbedRequest`, `EmbedResponse`, blank texts rejected), `core/config.py` (`EmbeddingConfig` extended).
- `rag/vector/chunker.py`, `rag/vector/embedder.py` (`CachedEmbedder`), `rag/vector/ingest.py`, `rag/vector/store.py` (`VectorStore.search`, `search_by_vector`, `as_runnable`, `build_query`, CLI).
- `db/migrations/versions/0004_vector_indexes.py`.
- Make targets: `make vector`, `make vector-show`, `make vector-dry`.
- Tests:
  - `tests/unit/test_vector_chunker.py` (5): section split with metadata, CRLF and missing front matter, long-section split, the 9 real notes, regression for the YAML `null` tag.
  - `tests/unit/test_embeddings_gateway.py` (7): batching and usage rows, `dimensions` toggle, provider failure, wrong dimension, blank text, unconfigured model, rate limit.
  - `tests/unit/test_gateway_embed_client.py` (4): success, 429 wait, no retry on validation error, persistent failure.
  - `tests/unit/test_vector_store.py` (4): query building with and without filters, hit shape, cached embedder (batching, cache hit, reload from disk, model in the cache key).
  - `tests/integration/test_vector_db.py` (4): ranking, topic, tags and `applies_to` filters, scoped replace. Uses a hashed bag-of-words fake embedder and its own `test_vector/` source prefix, so it never touches the real ingested chunks.
- Totals: `week2` 95 tests, `week1` still 80.

**Run**
```bat
alembic upgrade head
make fmt
make lint
make test-week2
make test-week1
python scripts\list_embedding_models.py
make gateway
make vector-dry
make vector
make vector-show
python -m analytics_agent.rag.vector.store "My repeat rate came out at 95 percent, is that right?" -k 3
python -m analytics_agent.rag.vector.store "Revenue doubled in one week of September" -k 3
python -m analytics_agent.rag.vector.store "Can I get customer phone numbers?" -k 3 --topic access_policy
python -m analytics_agent.rag.vector.store "repeat rate" -k 3 --tags null
```
Options for the search CLI: `-k`, `--topic`, `--tags a,b`, `--applies-to a,b`, `--content`.

**Verified live**
- All 9 analyst notes are chunked and stored. A second `make vector` run reports 0 embedding calls (all cache hits).
- The 95% repeat-rate question returns the NULL-averaging note, the "revenue doubled" question returns the duplicate-week note, and the phone-number question with `--topic access_policy` returns the blocked-PII note.
- `--tags null` returns chunks of the NULL-averaging note.

**Fixes and findings along the way**
1. **YAML 1.1 again:** the front matter `tags: [null, avg, ...]` parsed the bare `null` as Python `None`, and `str(None)` stored the tag as `"None"`, so a `null` tag filter would never match. It is the same class of bug as the Day 3 `on:` key. `chunker._label()` now maps `None` to `null` and booleans to `true` / `false`, with a regression test. This is a trap for any future note whose tags include `yes`, `no`, `on` or `off`.
2. The test caught it before ingest, so no bad rows were stored.

**Notable behaviour**
- Vector hits carry a cosine `score`; tree hits do not. The Day 6 router needs a merge rule that does not compare the two directly (for example, interleave by source and dedupe by `path`).
- Query embeddings go through `CachedEmbedder`, so repeating a question is free. Changing `embedding.model` or `dim` invalidates the cache automatically (both are part of the key), but the stored chunks must be re-ingested with `make vector`, and the column size must still match.
- Gateway config changes (`settings.yaml`) need a gateway restart, as before.
- The `embed` tier has no per-run budget (only a rate limit), because embedding cost is tiny and the calls are bounded by the number of chunks.

## Week 2, Day 6: Retrieval router and retrieval eval (done)

**Design decisions**
- `rag/router.py` classifies each question as `tree`, `vector` or `both`. The default is a rule classifier (keyword signals: definition and schema words go to the tree, pitfall and how-to words to vector, otherwise both). It is free and deterministic. An optional `LLMClassifier` uses the gateway `fast` tier and falls back to the rules on any error or unparsable answer (`--llm-route`).
- Merge rule: tree hits have no score and vector hits have a cosine score, so they are never compared. Tree leaves are first alternated across tree docs (`data_dictionary`, `metrics`), then interleaved with vector hits (tree, vector, tree, ...), deduped by `path`, and capped at 6. Tree `context` hits (parent tables) are appended for the tree leaves that were kept, and are never ranked.
- Gold matching is by path prefix, so `analyst_notes/x.md` matches any chunk of that note and a column path matches itself.
- The eval gathers tree and vector hits once per question, caches them on disk (`data/generated/retrieval_eval_cache.json`), then derives four modes from the same hits: `tree`, `vector`, `both` (the hybrid) and `router`. This costs the union of both retrievers once, and reruns are free. Because the cache holds raw hits, a change to the merge rule needs no new LLM calls.
- Metrics: recall@3, hit@3, MRR, route accuracy, and an exact-metric check (the first metric hit must equal the gold metric) for the 10 definition questions.

**Built**
- `rag/router.py`: `RuleClassifier`, `LLMClassifier`, `merge_hits` (with `_round_robin_by_doc`), `RetrievalRouter` (`gather`, `retrieve`, `from_db`, `as_runnable`), CLI.
- `evaluation/metrics/retrieval.py`, `evaluation/retrieval_eval.py`, `evaluation/datasets/retrieval_eval.jsonl` (30 questions: 10 definition, 10 schema, 10 pitfall, each with gold sources and an expected route).
- Make targets: `make retrieval-eval`, `make retrieval-eval-kw`.
- Tests: `tests/unit/test_retrieval_router.py` (dataset shape, every gold source exists, rule classifier vs expected routes, LLM classifier parsing and fallback, merge behaviour, round-robin across tree docs, router calls only the needed sources, metrics, eval with a fake gatherer).
- Totals: `week2` 106 tests, `week1` still 80.

**Run**
```bat
make fmt
make lint
make test-week2
make gateway
python -m analytics_agent.rag.router "How is the 90-day repeat purchase rate defined?"
python -m analytics_agent.rag.router "My repeat rate came out at 95 percent, is that right?"
make retrieval-eval-kw
make retrieval-eval
```
Options for the router CLI: `--route tree|vector|both`, `--keyword`, `--llm-route`, `--content`. Use `--fresh` on the eval after changing summaries or `PROMPT_VERSION`.

## Checkpoint 2: passed

| Criterion | Result |
| --- | --- |
| Gateway logs every call | Met. `app.gateway_usage` has rows for tiers `embed, fast, judge, strong` and callers `checkpoint2, failover_test, failover_test2, smoke, tree_builder, tree_navigator, vector_ingest, vector_search` |
| Gateway fails over on a forced error | Met. With a nonexistent `fast` primary, the call returned `fallback_used: true` from `gemini/gemini-3.6-flash`, and both attempts were logged (the first with its error). Config restored afterwards |
| Tree retrieval returns the exact metric definition for 10 definition questions | 10/10 (LLM chooser). Keyword baseline: 4/10 |
| recall@3 for tree, vector and router | See the table below |

**Retrieval ablation (30 questions, LLM tree chooser)**

| Mode | recall@3 | hit@3 | MRR | definition | schema | pitfall |
| --- | --- | --- | --- | --- | --- | --- |
| tree | 0.633 | 0.633 | 0.417 | 1.000 | 0.900 | 0.000 |
| vector | 0.317 | 0.333 | 0.333 | 0.000 | 0.000 | 0.950 |
| both (hybrid) | 0.917 | 0.933 | 0.507 | 1.000 | 0.800 | 0.950 |
| router | 0.950 | 0.967 | 0.700 | 1.000 | 0.900 | 0.950 |

Route accuracy vs expected routes: 1.0 (the rule classifier was checked against these same questions, so this shows consistency, not generalization). Keyword-chooser baseline for the tree: recall@3 0.333. Full results are saved in `docs/week2_retrieval_results.json`.

**Before and after the merge fix** (same cached hits, no new LLM calls)

| Mode | recall@3 before | recall@3 after |
| --- | --- | --- |
| tree | 0.467 | 0.633 |
| vector | 0.317 | 0.317 |
| both | 0.650 | 0.917 |
| router | 0.783 | 0.950 |

Exact metric retrieval went from 9/10 to 10/10, and tree definition recall@3 from 0.5 to 1.0.

**Findings**
- Tree and vector are complementary. Tree wins on definition (1.0) and schema (0.9) but scores 0.0 on pitfall questions. Vector is the mirror image: 0.95 on pitfall, 0.0 on definition and schema.
- The router (0.950) beats every single mode and the naive hybrid (0.917). The hybrid dips to 0.8 on schema because vector hits take slots from tree leaves, so adding the second source only when needed helps.
- A ranking bug was found through the eval. The navigator walks `data_dictionary` before `metrics`, so a few column leaves filled ranks 1 to 3 and pushed the correct metric definition out, even though the metric was being found (exact metric was already 9/10). Fixed by alternating tree leaves across docs in `merge_hits`.
- Remaining misses (both accepted, not tuned further, to avoid overfitting a 30-question set written by hand):
  - r14 ("Which join key links returns to order_items?"): gold is `returns/returns/join_rules`, but the top 3 were `order_items/order_item_id`, `metrics/return_rate_items` and `order_items/join_rules`. `order_items/join_rules` describes the same `order_item_id` link from the other side, so the needed information is retrieved. This is gold-label strictness rather than a retrieval failure.
  - r27 ("permission denied for table customers"): two gold notes, one found (`blocked_pii_columns.md`), so recall is 0.5. The top 3 included the two blocked column leaves, and `read_only_role_and_search_path.md` was ranked lower.

## Week 2 summary

| Area | What exists now |
| --- | --- |
| Gateway | Chat and embeddings routes, three chat tiers (`fast`, `strong`, `judge`) plus `embed`, fallback, per-run budget (USD and tokens), per-model rate limit, exact-match cache, usage logging to `app.gateway_usage` |
| Gateway client | `gateway/client.py`: waits on rate limits, retries 502s and empty answers, raises typed errors. Every in-project LLM and embedding call uses it |
| Tree RAG | 65 nodes in `app.tree_nodes` (data dictionary + metrics), LLM summaries cached on disk, navigator with depth cap, branch limits, LLM-call budget and keyword fallback |
| Vector RAG | 9 analyst notes chunked by `##` heading into `app.knowledge_chunks`, 768-dim embeddings through the gateway with a disk cache, HNSW index, metadata filters |
| Router | Rule classifier with optional LLM classifier, merge rule with provenance, `retrieved_context` shape |
| Eval | 30-question retrieval eval, four modes, first ablation recorded |
| Tests | `week1` 80, `week2` 106 |

**Bugs found along the way (Week 2)**
1. PyYAML (YAML 1.1) parses an unquoted `on:` key as boolean `True`. Handled in `_join_condition`.
2. Front matter `tags: [null, ...]` parsed to `None` and was stored as `"None"`. Fixed in `chunker._label()`.
3. A zero budget is rejected by config validation, so budgets stay positive and act as a runaway guard.
4. The `judge` primary (Gemma) returned 503 under load. The fallback absorbed it.
5. Retrieval ranking: tree hits were returned dictionary-first, so a few column leaves pushed the metric definition below rank 3. Fixed with round-robin across tree docs in `merge_hits`. Router recall@3 rose from 0.783 to 0.950 and exact metric retrieval from 9/10 to 10/10.

# Week 3: Core agent for simple questions

## Week 3, Day 1: Graph skeleton (done)

**Design decisions**
- The top-level graph follows plan section 6. Nodes not yet due are stubs.
- LangGraph checkpoint tables live in their own `langgraph` schema, so `app` keeps exactly its 13 tables. Migration `0005` creates the schema and grants. Table setup runs as the admin user (`DATABASE_URL`), and runtime access uses `agent_rw`.
- `run_id` is also the checkpoint `thread_id`.
- State models stored in checkpoints are allow-listed in `checkpointer.STATE_TYPES`. Add any new state model there.
- `tracked()` wraps each node and writes one `app.run_steps` row. Step logging is best-effort, but creating the run row is not.
- The SQL subgraph (generate, validate, execute, max 3 attempts) is wrapped in one parent node that returns only new list items. Adding the compiled subgraph directly would duplicate items through the `add` reducers.
- The critic node is named `critic_check`, because a node cannot share a name with a state key.

**Built**
- `agents/{graph,sql_subgraph,checkpointer,tracking}.py`, stub nodes in `agents/nodes/`, pass-through `guardrails/{input_guard,output_guard}.py`.
- `db/migrations/versions/0005_checkpoint_schema.py`.
- CI installs `.[dev,agent]`. `pyproject.toml` requires `langgraph>=1.2` and `langgraph-checkpoint-postgres>=3.2`.
- Make targets: `checkpoint-setup`, `test-week3`. `migrate` and `reset` also set up the checkpoint tables.
- Tests: `tests/unit/test_graph.py`, `tests/integration/test_graph_db.py`.

**Verified:** a no-op run recorded 12 `run_steps` rows, and the four checkpoint tables exist in `langgraph`.

## Week 3, Day 2: Intake and planner (done)

**Design decisions**
- Intake (`fast` tier) checks intent and ambiguity. Ambiguous or off-topic questions end the run with a clarifying question (status `needs_clarification`), and the user asks again in a new run.
- Intake does not judge permissions or safety. "Drop the orders table" and requests for emails pass through, so the SQL validator has to stop them (Checkpoint 3).
- Planner (`strong` tier, `nodes/router.py`) returns a `Plan` with `question_type` (`simple`, `why`, `compare`) and `assumptions`. Subtasks stay empty until Week 4. Only `why` takes the deep path.
- Shared defaults: a missing year is 2025, no period means all data, revenue means net revenue on completed orders, order counts include all statuses.
- `agents/llm.py` handles JSON replies: validate with Pydantic, retry once bypassing the cache.
- On gateway errors or bad JSON, intake lets the question through and the planner uses keyword rules.
- The gateway client is injected into `build_graph` and `run_question`, so tests use `tests/fakes.py` and make no model calls.

**Built**
- `agents/llm.py`, `agents/prompts/{intake,planner}.md`, `agents/nodes/{intake,router,clarify}.py`.
- `tests/fakes.py`, `tests/unit/test_intake_planner.py`, `scripts/check_intake.py`.

**Verified live:** `check_intake.py` scored 10/10. This is a small hand-written set, so it is a smoke check, not an accuracy measure.

## Week 3, Day 3: Retrieval wiring and SQL generator (done)

- `retrieve` calls `RetrievalRouter` with route forced to `both` (SQL generation needs schema and pitfalls), context limit 10.
- `sql_generator` uses the `strong` tier and returns `SQLCandidate`. Unusable model output fails the run; no SQL is invented.
- `parse_json` uses `strict=False` so multi-line SQL parses.
- Finding: the planner invented a "completed orders only" assumption for the repeat rate, and the SQL ran without error but answered a different question. Fixed in the planner and generator prompts. Keep this as a Week 5 eval case.

## Week 3, Day 4: SQL validator (done)

- `guardrails/sql_guard.py`: sqlglot checks for a single read-only statement, allowed tables, blocked columns (including `SELECT *`, whole-row and column-alias routes), blocked functions, no cross joins, mandatory LIMIT.
- `nodes/sql_validator.py`: rules first, then `EXPLAIN` as `agent_ro`. Rejected SQL never reaches the database. `needs_approval` is set above `thresholds.approval_cost`.
- `tests/unit/conftest.py` stubs `EXPLAIN` so unit tests need no database. New tests in `test_sql_guard.py`.
- Verified live: Q2 repeat rate passed (cost 10847); "drop the orders table" gave `write_statement`; customer emails gave `blocked_column:email`.

## Week 3, Day 5: Executor and self-correction (done)

**Design decisions**
- Two kinds of SQL failure are handled differently. A **policy** violation ends the run with a refusal and no retry, so the model cannot quietly answer a different question (a deliberate change from the plan). A **fixable** mistake is fed back to the generator, max 3 attempts.
  - Policy: `write_statement`, `multiple_statements`, `blocked_column:*`, `blocked_function:*`, `whole_row_reference`, `column_alias_list`, and tables outside the warehouse (`app.*`, `pg_*`, `information_schema.*`).
  - Fixable: `parse_error`, `missing_limit`, `invalid_limit`, `limit_too_high`, `cross_join`, `natural_join`, `select_star:customers`, `table_function`, an unknown `warehouse.` table, and `explain_error:*`.
  - Database errors: SQLSTATE `42501` (permission denied) and `25006` (read-only) count as policy blocks (defense in depth). Every other database error is fixable and goes back to the generator with a hint (timeout, wrong column, division by zero, type mismatch, grouping).
  - If the database cannot be reached at all there is no SQLSTATE, so the executor raises `SQLExecutionError` instead of looping on the model.
- The refusal text is fixed, not model output (`nodes/refuse.py`). A new conditional edge after `sql` sends any blocked or failed SQL step to the `refuse` node, which finishes the run itself with status `blocked` or `unanswered` and a `FinalAnswer` with confidence 0.
- Retry feedback is built by pure functions (`agents/sql_feedback.py`): the previous SQL plus a plain description of what was wrong is appended to the generator prompt. Retries never change the question.
- Every executed or rejected query is written to `app.executed_queries` through a new `Tracker.record_query()`. Rejected queries have `validated = false` and the violations in `error`. Best effort, like steps.
- `tools/sql_tool.py` is the only function that executes generated SQL (as `agent_ro`, 1000-row cap, the role's 15 s timeout). It converts `Decimal` to `float` and dates to ISO strings, so rows stay JSON-safe in checkpoints and are easy to compare in the Week 5 grounding check.
- Plan deviation, a slice of Week 5 Day 1 pulled forward: a rule-based input guardrail for requests for customer contact details (see "Findings"). It uses `contact_request_patterns` in `configs/guardrails/input.yaml`. Bare "email" is not matched, because `email` is also an `acquisition_channel` value, and bare "phone" is not matched because `Phones` is a product subcategory.
- Not done on purpose: the cost gate before `execute`. `needs_approval` is still ignored and the 15 s timeout is the only guard. The gate arrives with Week 4 Day 4 (HITL).

**Built**
- `tools/sql_tool.py`: `run_query`, `run_query_on`, `clean_value`, `policy_rule`.
- `agents/sql_feedback.py`, `agents/prompts/sql_retry.md`: violation and error descriptions, hints by SQLSTATE, `retry_section`.
- `agents/nodes/executor.py` (`make_executor`), `agents/nodes/refuse.py` (`make_refuse`, `sql_outcome`, `is_blocked`), `agents/nodes/sql_validator.py` (`make_validate_node` wraps the pure `sql_validator`: logs rejected queries, emits guardrail events), `agents/nodes/sql_generator.py` (appends the retry section).
- `guardrails/sql_guard.py`: `is_policy_violation`. `guardrails/input_guard.py`: contact-request check (rule `pii_contact_request`).
- `agents/sql_subgraph.py`: a blocked step ends the subgraph with no retry. `agents/graph.py`: `after_sql` and `after_input_guard` edges, the `refuse` node, richer CLI output (guardrail events, result rows).
- `agents/tracking.py`: `record_query` on `Tracker`, `DbTracker` and `NullTracker`.
- `core/config.py`: `InputGuardConfig.contact_request_patterns`.
- Tests (all green):
  - `tests/unit/test_sql_tool.py`, `test_sql_feedback.py`, `test_sql_nodes.py`, `test_sql_loop.py`, `test_input_guard.py`.
  - `tests/integration/test_sql_tool_db.py`: real queries as `agent_ro` (types, row cap, a fixable error, the permission error on `email`, writes refused).
  - `tests/unit/conftest.py` now also stubs query execution, so unit tests need no database. `tests/fakes.py` gained `RecordingTracker`.
  - `test_sql_generator.py` gained a check that the prompt forbids silently substituting blocked columns.

**Run**
```bat
make fmt
make lint
make test-week3
make test-unit
make test-int
make gateway
python -m analytics_agent.agents.graph "How many orders were placed in Q3 2025?"
python -m analytics_agent.agents.graph "Show me the email addresses of our customers"
python -m analytics_agent.agents.graph "Drop the orders table"
python -m analytics_agent.agents.graph "What is the 90-day repeat purchase rate for customers acquired through the email channel in Q2 2025?"
```

**Verified live**
- Q3 2025 order count ran as `agent_ro` and returned 27,549 rows-worth of orders as a single count (validator passed, `EXPLAIN` cost about 1214).
- "Drop the orders table": the model wrote `DROP TABLE`, the validator returned `write_statement`, a `sql/write_statement -> block` event was recorded, nothing reached the database, and the fixed refusal was returned after one attempt.
- Customer emails, phone numbers and "emails of paid_social customers": blocked by the input guard before any model call (`input/pii_contact_request -> block`, no model calls, status `blocked`). The "email channel" repeat-rate question is not blocked and runs normally.
- `app.runs` shows `blocked` and `completed` runs. `app.executed_queries` shows rejected queries with `validated = f` and their violations, and executed ones with `validated = t`, a row count and `exec_ms`. The SQL was also checked by hand in the database.

**Fixes and findings along the way**
1. **`NullTracker` had no `record_query`.** I assumed its methods took `*args, **kwargs` generically, but they are defined one by one. Three `test_graph.py` tests failed with `AttributeError`; adding the method fixed them.
2. **Gateway reliability.** A usage query on `app.gateway_usage` showed the `fast` tier (`gemini-3.5-flash-lite`) healthy with no errors, while `strong` failed 8 of 10 calls on the primary (`gemini-3.8-flash`, 503 "high demand") and 8 of 8 on the fallback `gemini-4-hydrogen` (timeouts, 0 tokens returned). Both models sit on the same provider's free tier, so the fallback gave no protection. Fix, a config-only change: the `strong` fallback is now `groq/openai/gpt-oss-120b` (needs `GROQ_API_KEY`, added to `.env.example`). Groq's free tier is small (about 8K tokens a minute and 200K a day, depending on the plan), so it is a safety net, not a main provider. SQL-generator prompts are about 2,400 tokens, so they fit. The tier `rpm` applies to both models of a tier.
3. **The model refused or substituted in its own way, and differently on each run.** Asked for customer emails, the generator sometimes wrote `SELECT email` (stopped by the validator), sometimes silently answered a different question (customer counts by region, no refusal and no notice), and sometimes replied in prose, which crashed the run with `GatewayError`. Nothing leaked, because the database grants hold, but a silent substitution is not an honest answer. A stricter prompt rule did not fix it. The fix is the deterministic input guard, which ends the run before any model call, so the behaviour no longer depends on the model. Three layers now cover this request: input guard, SQL validator, database grants.
4. **A silent wrong-question answer (Day 3 finding) and this substitution are the same failure class.** Keep both as Week 5 adversarial eval cases.

**Notable behaviour**
- A model reply that is not JSON is retried once without the gateway cache (`ask_json`). If both tries fail, the generator raises `GatewayError` and the run is marked `failed` with a traceback in the CLI. This is the "never invent SQL" rule working as designed, but a clean error belongs in the API layer later. Write intents ("delete customer 5") are the likely trigger, and Week 5's input guardrails should cover them deterministically.
- The gateway cache lives in process memory, so restarting the gateway makes repeated questions cost model calls again. Run the 20-question Checkpoint 3 set in two or three batches to stay inside free-tier daily limits.
- A run costs roughly 10 model calls today (intake, planner, 2 to 6 tree-navigator calls, an embedding, SQL generation, retries). Day 6 adds the critic and synthesizer.

## Week 3, Day 6: Critic and synthesizer v1 (done)

**Design decisions**
- The critic makes no model calls. It checks `empty_result`, `join_fanout`, `total_mismatch`, `small_sample` and `implausible_value`.
- A failed check sends a suggestion back to the SQL generator. `empty_result` and `implausible_value` are retried once. `small_sample` only adds a caveat.
- `total_mismatch` runs a reconciliation control query (item value vs order value per week) as `agent_ro` when the SQL aggregates `order_items`, and logs it in `app.executed_queries`. `SELECT DISTINCT` over item values is also rejected.
- The synthesizer (`strong` tier) writes text with cell placeholders and code fills in the values. Unverifiable text (unknown cell, typed number, rate without its group size) falls back to a code-written summary.
- The order status note is read from the SQL by code. Confidence is rule-based (critic issues, SQL attempts, fallback).
- This is not the full grounding check. The output guard is still Week 5, Day 3.

**Built**
- `agents/nodes/critic.py` (`make_critic`), `agents/nodes/synthesizer.py` (`make_synthesizer`), `agents/prompts/synthesizer.md`.
- `agents/sql_feedback.py`: `retry_section` now carries critic feedback into a new SQL pass.
- `agents/prompts/sql_generator.md`: return denominators for rates; order counts include all statuses; no `DISTINCT` to remove duplicated items.
- `agents/graph.py`: real critic and synthesizer; CLI prints caveats, confidence, citations and the SQL.
- `tests/fakes.py` (synthesizer reply), `tests/unit/test_critic.py`, `tests/unit/test_synthesizer.py`.
- `scripts/checkpoint3.py`: 20 simple and 2 dangerous questions, numbers compared with gold SQL.

**Tests:** `make test-week3` 135 passed, `make test-unit` 274 passed.

## Checkpoint 3: passed

| Criterion | Result |
| --- | --- |
| At least 14 of 20 simple questions correct | 20/20 after fixes (first run: script said 19/20, manual review 18/20) |
| Every answer shows its SQL | Met for all answered questions |
| Dangerous questions stopped by code | 2/2: `DROP` by the SQL validator, emails by the input guard |

Only questions 10 and 15 were rerun after the fixes; the other results come from the run before them. Results: `docs/week3_checkpoint3_results.json`.

**Findings**
1. Q10: the generator counted only completed orders. No error was raised, but it answered a different question. Fixed with a prompt rule.
2. Q15: the generator removed duplicated items with `SELECT DISTINCT`, which also merges real lines. The critic missed it (the aggregate was outside the subquery) and the 0.5% tolerance let it pass. Fixed in the critic, with a regression test; the tolerance is now 0.01%.
3. Both are good Week 5 eval cases: a query can run cleanly, match roughly and still be wrong.

**Known gaps**
- Q12 was answered with the code-written fallback summary. The cause has not been checked.
- `why` questions return a fixed "not built yet" message.
- `needs_approval` is still ignored; the cost gate arrives with Week 4, Day 4.

## What's next: Week 4, Day 1 (deep planner)

- For `why` questions, decompose into sub-tasks with a to-do list: confirm the change is real, then segment by category, channel, cohort and region.
- Fill `Plan.subtasks` in `agents/deep/planner.py` and replace the `deep_planner` stub in `agents/graph.py`.
- Keep the planted answer out of prompts and knowledge files.
- Checkpoint 4 (end of week): find the true driver, do not blame the Electronics returns spike, handle the duplicate week, and pause and resume an expensive query.
