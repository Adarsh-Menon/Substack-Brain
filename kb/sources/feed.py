"""RSS/Atom feed loading: derive the publication and its latest entries."""

import re
from datetime import UTC, datetime
from time import struct_time
from typing import Any, TypedDict

import feedparser
import httpx

from kb.sources.urls import canonical_id, host_of


class FeedEntry(TypedDict):
    url: str
    canonical_id: str
    title: str
    author: str | None
    published_at: str | None  # ISO-8601


class FeedInfo(TypedDict):
    slug: str
    name: str
    feed_url: str
    homepage: str
    entries: list[FeedEntry]


def _iso(t: struct_time | None) -> str | None:
    if not t:
        return None
    return datetime(*t[:6], tzinfo=UTC).isoformat()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "publication"


def parse_feed(raw: bytes | str, feed_url: str, limit: int) -> FeedInfo:
    parsed: Any = feedparser.parse(raw)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"could not parse feed {feed_url}: {parsed.bozo_exception}")

    homepage = parsed.feed.get("link") or f"https://{host_of(feed_url)}"
    name = parsed.feed.get("title") or host_of(homepage)

    entries: list[FeedEntry] = []
    for e in parsed.entries:
        link = e.get("link")
        if not link:
            continue
        entries.append(
            FeedEntry(
                url=link,
                canonical_id=canonical_id(link),
                title=e.get("title") or link,
                author=e.get("author"),
                published_at=_iso(e.get("published_parsed") or e.get("updated_parsed")),
            )
        )
    # Most recent first; entries without a date sink to the end.
    entries.sort(key=lambda x: x["published_at"] or "", reverse=True)

    return FeedInfo(
        slug=slugify(host_of(homepage).split(".")[0] if host_of(homepage) else name),
        name=name,
        feed_url=feed_url,
        homepage=homepage.rstrip("/"),
        entries=entries[:limit],
    )


async def fetch_feed(feed_url: str, *, timeout: float, user_agent: str) -> bytes:
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=True, headers={"User-Agent": user_agent}
    ) as client:
        resp = await client.get(feed_url)
        resp.raise_for_status()
        return resp.content
