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
- [x] Week 1: foundations and data. **Checkpoint 1 passed** (80 `week1` tests)
- [x] Week 2 Day 1-2: LLM gateway (fallback, per-run budget, rate limit, exact-match cache)
- [x] Week 2 Day 3-4: vectorless tree index and navigator
- [x] Week 2 Day 5: vector RAG (gateway embeddings, pgvector HNSW)
- [x] Week 2 Day 6: retrieval router and retrieval eval. **Checkpoint 2 passed**
- [ ] Week 3: core agent for simple questions (LangGraph, SQL generator, validator, executor, critic)

## Retrieval results (Week 2)

30 questions (10 definition, 10 schema, 10 pitfall).

| Mode | recall@3 | MRR |
| --- | --- | --- |
| Tree only | `0.633` | `0.417` |
| Vector only | `0.317` | `0.333` |
| Hybrid (both) | `0.917` | `0.507` |
| Router | `0.950` | `0.700` |

Exact metric definition retrieved for `<10/10>` definition questions.
Reproduce: `make gateway`, then `make retrieval-eval`.

## Run the API
```bash
uvicorn analytics_agent.api.main:app --port 8000
curl http://localhost:8000/health
```
