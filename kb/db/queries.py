"""Every SQL statement the app runs, in one place."""

import json
from typing import Any

from psycopg_pool import AsyncConnectionPool


def vector_literal(values: list[float]) -> str:
    """pgvector's text input format: ``[0.1,0.2,...]``."""
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"


# --- publications / cursors -------------------------------------------------


async def upsert_publication(
    pool: AsyncConnectionPool, *, slug: str, name: str, feed_url: str, homepage: str, host: str
) -> int:
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO publications (slug, name, feed_url, homepage, host)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (feed_url) DO UPDATE
               SET name = EXCLUDED.name, homepage = EXCLUDED.homepage,
                   host = EXCLUDED.host, updated_at = now()
            RETURNING id
            """,
            (slug, name, feed_url, homepage, host),
        )
        row: Any = await cur.fetchone()
        return int(row["id"])


async def publication_for_host(pool: AsyncConnectionPool, host: str) -> int | None:
    async with pool.connection() as conn:
        cur = await conn.execute("SELECT id FROM publications WHERE host = %s LIMIT 1", (host,))
        row: Any = await cur.fetchone()
        return int(row["id"]) if row else None


async def update_cursor(
    pool: AsyncConnectionPool,
    publication_id: int,
    latest_published: str | None,
    latest_canonical: str | None,
) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            """
            INSERT INTO cursors (publication_id, latest_published, latest_canonical)
            VALUES (%s, %s, %s)
            ON CONFLICT (publication_id) DO UPDATE
               SET last_checked_at = now(),
                   latest_published = EXCLUDED.latest_published,
                   latest_canonical = EXCLUDED.latest_canonical
            """,
            (publication_id, latest_published, latest_canonical),
        )


# --- articles / passages ----------------------------------------------------


async def existing_canonical_ids(pool: AsyncConnectionPool, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    async with pool.connection() as conn:
        cur = await conn.execute(
            "SELECT canonical_id FROM articles WHERE canonical_id = ANY(%s)", (ids,)
        )
        return {r["canonical_id"] for r in await cur.fetchall()}  # type: ignore[call-overload]


async def persist_article(
    pool: AsyncConnectionPool,
    *,
    publication_id: int | None,
    canonical_id: str,
    url: str,
    title: str | None,
    author: str | None,
    published_at: str | None,
    content: str,
    content_hash: str,
    chunks: list[str],
    embeddings: list[list[float]],
) -> int:
    """Upsert the article and its passages in a single transaction."""
    async with pool.connection() as conn, conn.transaction():
        cur = await conn.execute(
            """
            INSERT INTO articles (publication_id, canonical_id, url, title, author,
                                  published_at, content, content_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (canonical_id) DO UPDATE
               SET url = EXCLUDED.url, title = EXCLUDED.title, author = EXCLUDED.author,
                   published_at = EXCLUDED.published_at, content = EXCLUDED.content,
                   content_hash = EXCLUDED.content_hash, ingested_at = now()
            RETURNING id
            """,
            (publication_id, canonical_id, url, title, author, published_at, content, content_hash),
        )
        row: Any = await cur.fetchone()
        article_id = int(row["id"])
        async with conn.cursor() as c:
            await c.executemany(
                """
                INSERT INTO passages (article_id, chunk_index, content, embedding)
                VALUES (%s, %s, %s, %s::vector)
                ON CONFLICT (article_id, chunk_index) DO UPDATE
                   SET content = EXCLUDED.content, embedding = EXCLUDED.embedding
                """,
                [
                    (article_id, i, chunk, vector_literal(emb))
                    for i, (chunk, emb) in enumerate(zip(chunks, embeddings, strict=True))
                ],
            )
        # If the article got shorter, drop the chunks that no longer exist.
        await conn.execute(
            "DELETE FROM passages WHERE article_id = %s AND chunk_index >= %s",
            (article_id, len(chunks)),
        )
        return article_id


async def counts(pool: AsyncConnectionPool) -> dict[str, int]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "SELECT (SELECT count(*) FROM articles) AS articles,"
            "       (SELECT count(*) FROM passages) AS passages"
        )
        row: Any = await cur.fetchone()
        return {"articles": int(row["articles"]), "passages": int(row["passages"])}


# --- search -----------------------------------------------------------------

_RESULT_COLUMNS = """
    p.id AS passage_id, p.chunk_index, p.content,
    a.title, a.author, a.url, a.published_at
"""


async def search_passages_bm25(
    pool: AsyncConnectionPool, query: str, limit: int
) -> list[dict[str, Any]]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT {_RESULT_COLUMNS},
                   ts_rank_cd(p.tsv, q, 32) AS rank
              FROM passages p
              JOIN articles a ON a.id = p.article_id,
                   websearch_to_tsquery('english', %s) q
             WHERE p.tsv @@ q
             ORDER BY rank DESC
             LIMIT %s
            """,
            (query, limit),
        )
        return list(await cur.fetchall())  # type: ignore[arg-type]


async def search_passages_dense(
    pool: AsyncConnectionPool, query_embedding: list[float], limit: int
) -> list[dict[str, Any]]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT {_RESULT_COLUMNS},
                   1 - (p.embedding <=> %s::vector) AS rank
              FROM passages p
              JOIN articles a ON a.id = p.article_id
             ORDER BY p.embedding <=> %s::vector
             LIMIT %s
            """,
            (vector_literal(query_embedding), vector_literal(query_embedding), limit),
        )
        return list(await cur.fetchall())  # type: ignore[arg-type]


# --- jobs / costs -----------------------------------------------------------


async def create_job(
    pool: AsyncConnectionPool,
    event_id: str,
    kind: str,
    request: dict[str, Any],
    canonical_ids: list[str] | None = None,
) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            """
            INSERT INTO jobs (event_id, kind, request, canonical_ids)
            VALUES (%s, %s, %s::jsonb, %s)
            ON CONFLICT (event_id) DO UPDATE
               SET kind = EXCLUDED.kind, request = EXCLUDED.request,
                   canonical_ids = COALESCE(jobs.canonical_ids, EXCLUDED.canonical_ids)
            """,
            (event_id, kind, json.dumps(request), canonical_ids),
        )


async def set_job_articles(pool: AsyncConnectionPool, event_id: str, ids: list[str]) -> None:
    """Called by add-publication; upserts in case it runs before create_job."""
    async with pool.connection() as conn:
        await conn.execute(
            """
            INSERT INTO jobs (event_id, kind, canonical_ids) VALUES (%s, 'publication', %s)
            ON CONFLICT (event_id) DO UPDATE
               SET canonical_ids = EXCLUDED.canonical_ids, updated_at = now()
            """,
            (event_id, ids),
        )


async def add_job_failure(
    pool: AsyncConnectionPool, event_id: str, failure: dict[str, Any]
) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            """
            INSERT INTO jobs (event_id, kind, failures) VALUES (%s, 'unknown', %s::jsonb)
            ON CONFLICT (event_id) DO UPDATE
               SET failures = jobs.failures || EXCLUDED.failures, updated_at = now()
            """,
            (event_id, json.dumps([failure])),
        )


async def get_job(pool: AsyncConnectionPool, event_id: str) -> dict[str, Any] | None:
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT j.*,
                   (SELECT count(*) FROM articles a
                     WHERE a.canonical_id = ANY(j.canonical_ids)) AS articles_done,
                   ARRAY(SELECT a.canonical_id FROM articles a
                          WHERE a.canonical_id = ANY(j.canonical_ids)) AS done_ids
              FROM jobs j WHERE j.event_id = %s
            """,
            (event_id,),
        )
        row: Any = await cur.fetchone()
        return dict(row) if row else None


async def log_cost(
    pool: AsyncConnectionPool,
    *,
    provider: str,
    model: str,
    purpose: str,
    ref: str | None,
    tokens: int,
    usd: float,
) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "INSERT INTO costs (provider, model, purpose, ref, tokens, usd)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (provider, model, purpose, ref, tokens, usd),
        )
