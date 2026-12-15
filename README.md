# Substack-Brain

Ingest Substack newsletters (RSS feeds) into Postgres + pgvector through a
durable, event-driven Inngest pipeline, then search them with BM25-style
full-text and dense vector retrieval.

```
POST /publications ─▶ kb/publication.added ─▶ add-publication ─▶ kb/article.discovered (×5)
                                                                        │
POST /articles ────────────────────────────────────────────────────────▶ ingest-article
                     check-allowlist → fetch-html → parse → chunk → embed → persist → emit
```

## Quick start

Requires Docker, [uv](https://docs.astral.sh/uv/) and `make`.

```bash
cp .env.example .env          # set OPENAI_API_KEY
make start                    # infra up → migrations → API on :8000 (foreground)

# in a second terminal
curl localhost:8000/health
curl -X POST localhost:8000/publications -H "Content-Type: application/json" \
     -d '{"feed_url": "https://theneuralmaze.com/feed"}'
curl localhost:8000/jobs/<event_id>
curl "localhost:8000/search?q=agents&mode=sparse"   # or mode=dense
```

| URL | What |
| --- | --- |
| http://localhost:8000/docs | API (Swagger UI) |
| http://localhost:8288 | Inngest dev server — functions, runs, events |
| http://localhost:8081 | Adminer — browse Postgres (System: PostgreSQL, Server: `postgres`) |

`make stop` keeps your data; `make reset` empties the tables; `make nuke`
removes containers and the data volume. `make check` runs ruff, mypy and
pytest without Docker.

The full walkthrough is in [docs/Part-01.md](docs/Part-01.md).

## Layout

```
kb/main.py            FastAPI app + Inngest endpoint (/api/inngest)
kb/functions/         Inngest functions: add-publication, ingest-article
kb/sources/           feed parsing, URL canonicalisation, HTML cleaning, chunking
kb/retrieval/         sparse (tsvector) and dense (pgvector) search
kb/db/                pool, migrations runner, all SQL
migrations/           schema (idempotent)
infra/                docker-compose: postgres (pgvector), adminer, inngest-dev
tests/                no-Docker tests
```
