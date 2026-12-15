"""``add-publication``: fetch a feed, record the publication, fan out new articles."""

from typing import Any, cast

import inngest

from kb.config import get_settings
from kb.db import queries
from kb.db.pool import get_pool
from kb.inngest_client import ARTICLE_DISCOVERED, PUBLICATION_ADDED, inngest_client
from kb.sources.feed import FeedEntry, FeedInfo, fetch_feed, parse_feed
from kb.sources.urls import host_of


async def _fetch_feed(feed_url: str) -> dict[str, Any]:
    s = get_settings()
    raw = await fetch_feed(feed_url, timeout=s.http_timeout_seconds, user_agent=s.user_agent)
    return dict(parse_feed(raw, feed_url, limit=s.articles_per_publication))


async def _upsert_publication(feed: dict[str, Any]) -> int:
    pool = await get_pool()
    pub_id = await queries.upsert_publication(
        pool,
        slug=feed["slug"],
        name=feed["name"],
        feed_url=feed["feed_url"],
        homepage=feed["homepage"],
        host=host_of(feed["homepage"]),
    )
    entries: list[FeedEntry] = feed["entries"]
    newest = entries[0] if entries else None
    await queries.update_cursor(
        pool,
        pub_id,
        newest["published_at"] if newest else None,
        newest["canonical_id"] if newest else None,
    )
    return pub_id


async def _find_new(job_id: str, feed: dict[str, Any]) -> list[dict[str, Any]]:
    """Record which articles this job covers, and return the ones not yet stored."""
    pool = await get_pool()
    entries: list[FeedEntry] = feed["entries"]
    ids = [e["canonical_id"] for e in entries]
    await queries.set_job_articles(pool, job_id, ids)
    have = await queries.existing_canonical_ids(pool, ids)
    return [dict(e) for e in entries if e["canonical_id"] not in have]


@inngest_client.create_function(
    fn_id="add-publication",
    name="Add publication",
    trigger=inngest.TriggerEvent(event=PUBLICATION_ADDED),
    retries=3,
)
async def add_publication(ctx: inngest.Context) -> dict[str, Any]:
    feed_url = str(ctx.event.data["feed_url"])
    job_id = ctx.event.id

    feed = cast(FeedInfo, await ctx.step.run("fetch-feed", _fetch_feed, feed_url))
    pub_id = await ctx.step.run("upsert-publication", _upsert_publication, dict(feed))
    new = await ctx.step.run("find-new-articles", _find_new, job_id, dict(feed))

    if new:
        await ctx.step.send_event(
            "fan-out",
            [
                inngest.Event(
                    name=ARTICLE_DISCOVERED,
                    data={**entry, "publication_id": pub_id, "job_id": job_id},
                )
                for entry in new
            ],
        )

    return {
        "publication_id": pub_id,
        "articles_in_feed": len(feed["entries"]),
        "articles_emitted": len(new),
        "already_ingested": len(feed["entries"]) - len(new),
    }
