"""``ingest-article``: seven durable steps from URL to searchable passages.

    check-allowlist → fetch-html → parse → chunk → embed → persist → emit

Each step's return value is recorded by Inngest the moment it succeeds. If the
process dies during ``embed``, the retry replays the function and the first
four steps return their recorded results instantly — the article is not
fetched or parsed again, and nothing before ``embed`` is re-executed.
"""

import asyncio
import logging
from typing import Any, cast

import inngest

from kb.config import get_settings
from kb.db import queries
from kb.db.pool import get_pool
from kb.embeddings import embed_texts
from kb.inngest_client import ARTICLE_DISCOVERED, ARTICLE_INGESTED, inngest_client
from kb.sources.chunking import chunk_text
from kb.sources.html import fetch_html, parse_html
from kb.sources.urls import host_of

# Step handlers log only when they actually execute. A step whose result
# Inngest already recorded is replayed without calling its handler, so after a
# kill/restart these lines show exactly which steps re-ran.
log = logging.getLogger("kb.ingest")


async def _check_allowlist(url: str) -> int | None:
    """Only fetch from hosts of publications we know about (or configured extras).

    Returns the matching publication id, so articles sent directly to
    ``POST /articles`` still get linked to their publication.
    """
    host = host_of(url)
    log.info("[check-allowlist] %s", host)
    pub_id = await queries.publication_for_host(await get_pool(), host)
    if pub_id is None and host not in get_settings().extra_hosts:
        raise inngest.NonRetriableError(
            f"host {host!r} is not allowlisted: add its publication first, "
            "or list it in EXTRA_ALLOWED_HOSTS"
        )
    return pub_id


async def _fetch(url: str) -> str:
    log.info("[fetch-html] %s", url)
    s = get_settings()
    return await fetch_html(url, timeout=s.http_timeout_seconds, user_agent=s.user_agent)


async def _parse(html: str) -> dict[str, Any]:
    parsed = parse_html(html)
    log.info("[parse] %s (%d chars)", parsed["title"], len(parsed["text"]))
    if not parsed["text"]:
        raise inngest.NonRetriableError("page contained no article text")
    return dict(parsed)


async def _chunk(text: str) -> list[str]:
    s = get_settings()
    chunks = chunk_text(text, s.chunk_size, s.chunk_overlap)
    log.info("[chunk] %d chunks", len(chunks))
    return chunks


async def _embed(chunks: list[str], canonical_id: str) -> list[list[float]]:
    log.info("[embed] embedding %d chunks for %s", len(chunks), canonical_id)
    delay = get_settings().demo_embed_delay_seconds
    if delay > 0:
        log.info("[embed] DEMO_EMBED_DELAY_SECONDS=%s: sleeping - Ctrl+C now to test resume", delay)
        await asyncio.sleep(delay)
    vectors = await embed_texts(chunks, purpose="ingest", ref=canonical_id)
    log.info("[embed] done: %d vectors", len(vectors))
    return vectors


async def _persist(
    data: dict[str, Any],
    publication_id: int | None,
    parsed: dict[str, Any],
    chunks: list[str],
    embeddings: list[list[float]],
) -> int:
    log.info("[persist] %s (%d passages)", data["canonical_id"], len(chunks))
    return await queries.persist_article(
        await get_pool(),
        publication_id=publication_id,
        canonical_id=data["canonical_id"],
        url=data["url"],
        title=parsed.get("title") or data.get("title"),
        author=parsed.get("author") or data.get("author"),
        published_at=data.get("published_at"),
        content=parsed["text"],
        content_hash=parsed["content_hash"],
        chunks=chunks,
        embeddings=embeddings,
    )


async def _record_failure(ctx: inngest.Context) -> None:
    """on_failure: runs once, after the last retry of a run has failed."""
    failed = cast(dict[str, Any], ctx.event.data)
    original = cast(dict[str, Any], failed.get("event") or {})
    data = cast(dict[str, Any], original.get("data") or {})
    error = cast(dict[str, Any], failed.get("error") or {})
    job_id = data.get("job_id") or original.get("id")
    if not job_id:
        return
    await queries.add_job_failure(
        await get_pool(),
        str(job_id),
        {
            "canonical_id": data.get("canonical_id"),
            "url": data.get("url"),
            "error": error.get("message") or str(error) or "unknown error",
            "run_id": failed.get("run_id"),
        },
    )


@inngest_client.create_function(
    fn_id="ingest-article",
    name="Ingest article",
    trigger=inngest.TriggerEvent(event=ARTICLE_DISCOVERED),
    retries=3,
    concurrency=[inngest.Concurrency(limit=5)],
    on_failure=_record_failure,
)
async def ingest_article(ctx: inngest.Context) -> dict[str, Any]:
    data = dict(ctx.event.data)
    url = str(data["url"])
    canonical_id = str(data["canonical_id"])

    publication_id = await ctx.step.run("check-allowlist", _check_allowlist, url)
    if publication_id is None and data.get("publication_id") is not None:
        publication_id = int(cast(int, data["publication_id"]))
    html = await ctx.step.run("fetch-html", _fetch, url)
    parsed = await ctx.step.run("parse", _parse, html)
    chunks = await ctx.step.run("chunk", _chunk, str(parsed["text"]))
    embeddings = await ctx.step.run("embed", _embed, chunks, canonical_id)
    article_id = await ctx.step.run(
        "persist", _persist, data, publication_id, parsed, chunks, embeddings
    )
    await ctx.step.send_event(
        "emit",
        inngest.Event(
            name=ARTICLE_INGESTED,
            data={
                "article_id": article_id,
                "canonical_id": canonical_id,
                "passages": len(chunks),
                "job_id": data.get("job_id") or ctx.event.id,
            },
        ),
    )
    return {"article_id": article_id, "canonical_id": canonical_id, "passages": len(chunks)}
