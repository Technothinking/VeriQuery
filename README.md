# Trustworthy Analytics Agent (VeriQuery)

Multi-agent, RAG-based text-to-SQL analytics system with guardrails, an evaluation harness and an LLM gateway.

## Quickstart
```bash
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
make install
make up        # Postgres 16 + pgvector
make migrate
make seed
make test
```
## Status
- [x] Week 1 Day 1: scaffold
- [x] Week 1 Day 2: warehouse DDL + generator
- [x] Week 1 Day 3: planted anomalies + data tests
- [x] Week 1 Day 4: app schema, `agent_rw` / `agent_ro` roles
- [x] Week 1 Day 5: knowledge sources (data dictionary, metric definitions, analyst notes)
- [x] Week 1 Day 6: Pydantic schemas, config loader, structured logging, FastAPI `/health`
- [x] **Checkpoint 1 passed** (80 `week1` tests green)
- [x] Week 2 Day 1: gateway core (`make gateway`, port 8001)
- [x] Week 2 Day 2: gateway controls (fallback, per-run budget, rate limit, exact-match cache)
- [ ] Week 2 Day 3-6: tree index, navigator, vector RAG, retrieval router

## Run the API
```bash
uvicorn analytics_agent.api.main:app --port 8000
curl http://localhost:8000/health
```
