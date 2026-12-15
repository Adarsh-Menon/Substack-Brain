-- Part-01 schema. Idempotent: safe to run on every `make start`.
-- Six tables: publications, articles, passages, cursors, jobs, costs.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS publications (
    id          BIGSERIAL PRIMARY KEY,
    slug        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    feed_url    TEXT NOT NULL UNIQUE,
    homepage    TEXT NOT NULL,
    host        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS articles (
    id              BIGSERIAL PRIMARY KEY,
    publication_id  BIGINT REFERENCES publications(id) ON DELETE CASCADE,
    canonical_id    TEXT NOT NULL UNIQUE,
    url             TEXT NOT NULL,
    title           TEXT,
    author          TEXT,
    published_at    TIMESTAMPTZ,
    content         TEXT NOT NULL,
    content_hash    TEXT NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS passages (
    id           BIGSERIAL PRIMARY KEY,
    article_id   BIGINT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    chunk_index  INT NOT NULL,
    content      TEXT NOT NULL,
    embedding    vector(1536) NOT NULL,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (article_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS passages_tsv_idx ON passages USING GIN (tsv);
CREATE INDEX IF NOT EXISTS passages_embedding_idx
    ON passages USING hnsw (embedding vector_cosine_ops);

-- Where we last saw each publication's feed.
CREATE TABLE IF NOT EXISTS cursors (
    publication_id    BIGINT PRIMARY KEY REFERENCES publications(id) ON DELETE CASCADE,
    last_checked_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    latest_published  TIMESTAMPTZ,
    latest_canonical  TEXT
);

-- One row per POST /publications (or /articles) request, keyed by event id.
CREATE TABLE IF NOT EXISTS jobs (
    event_id        TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    request         JSONB NOT NULL DEFAULT '{}'::jsonb,
    canonical_ids   TEXT[],          -- articles this job is responsible for
    failures        JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every paid API call.
CREATE TABLE IF NOT EXISTS costs (
    id          BIGSERIAL PRIMARY KEY,
    provider    TEXT NOT NULL,
    model       TEXT NOT NULL,
    purpose     TEXT NOT NULL,          -- 'ingest' | 'query'
    ref         TEXT,                   -- canonical_id, or the query text
    tokens      INT NOT NULL,
    usd         NUMERIC(12, 6) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
