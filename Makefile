.PHONY: install up down reset migrate seed test test-unit test-int test-week1 test-week2 gateway lint fmt psql check tree tree-offline tree-show vector vector-show vector-dry retrieval-eval retrieval-eval-kw checkpoint-setup test-week3

install:
	pip install -e ".[dev,agent,ui]"

up:
	docker compose up -d --build --wait

down:
	docker compose down

migrate:
	alembic upgrade head
	python -m analytics_agent.agents.checkpointer

seed:
	python -m analytics_agent.data_gen.plant_anomalies

# Full clean rebuild: wipe the volume, recreate schemas, migrate, load data with anomalies.
reset:
	docker compose down -v
	docker compose up -d --build --wait
	alembic upgrade head
	python -m analytics_agent.agents.checkpointer
	python -m analytics_agent.data_gen.plant_anomalies

test:
	python -m pytest -q

test-unit:
	python -m pytest -q -m "not integration"

test-int:
	python -m pytest -q -m integration

test-week1:
	python -m pytest -q -m week1

lint:
	ruff check src tests && ruff format --check src tests

fmt:
	ruff check --fix src tests && ruff format src tests

psql:
	docker compose exec db psql -U postgres -d analytics

check:
	docker compose exec -T db psql -U postgres -d analytics < data/ground_truth/hand_check.sql

test-week2:
	python -m pytest -q -m week2

gateway:
	uvicorn analytics_agent.gateway.app:app --port 8001

tree:
	python -m analytics_agent.rag.tree_index.builder

tree-offline:
	python -m analytics_agent.rag.tree_index.builder --no-llm

tree-show:
	python -m analytics_agent.rag.tree_index.builder --show

vector:
	python -m analytics_agent.rag.vector.ingest

vector-show:
	python -m analytics_agent.rag.vector.ingest --show

vector-dry:
	python -m analytics_agent.rag.vector.ingest --dry-run

retrieval-eval:
	python -m analytics_agent.evaluation.retrieval_eval --verbose

retrieval-eval-kw:
	python -m analytics_agent.evaluation.retrieval_eval --keyword --verbose

checkpoint-setup:
	python -m analytics_agent.agents.checkpointer

test-week3:
	python -m pytest -q -m week3
