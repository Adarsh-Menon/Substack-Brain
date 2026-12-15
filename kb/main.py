"""FastAPI app: the HTTP surface of Substack Brain.

Fast reads (``/health``, ``/search``, ``/jobs``) hit Postgres directly. Slow
work (``POST /publications``, ``POST /articles``) only sends an Inngest event
and returns a handle you can poll.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from enum import StrEnum
from typing import Annotated, Any

import httpx
import inngest
import inngest.fast_api
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, HttpUrl

from kb import __version__
from kb.config import get_settings
from kb.db import queries
from kb.db.pool import close_pool, get_pool
from kb.functions import ALL_FUNCTIONS
from kb.inngest_client import ARTICLE_DISCOVERED, PUBLICATION_ADDED, inngest_client
from kb.jobs import describe_job, fetch_run_status, trace_url
from kb.retrieval import dense, sparse
from kb.sources.urls import canonical_id

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_pool()


app = FastAPI(title="Substack Brain", version=__version__, lifespan=lifespan)
inngest.fast_api.serve(app, inngest_client, ALL_FUNCTIONS)


class SearchMode(StrEnum):
    sparse = "sparse"
    dense = "dense"


class PublicationIn(BaseModel):
    feed_url: HttpUrl


class ArticleIn(BaseModel):
    url: HttpUrl


class JobHandle(BaseModel):
    event_id: str
    trace_url: str
    status: str = "queued"


@app.get("/health")
async def health() -> dict[str, Any]:
    out: dict[str, Any] = {"status": "ok", "database": "ok", "inngest": "ok"}
    try:
        out.update(await queries.counts(await get_pool()))
    except Exception as exc:  # noqa: BLE001 - report, don't crash
        out["database"] = f"error: {exc.__class__.__name__}"
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(get_settings().inngest_base_url)
            if resp.status_code >= 500:
                out["inngest"] = f"error: HTTP {resp.status_code}"
    except httpx.HTTPError as exc:
        out["inngest"] = f"error: {exc.__class__.__name__}"
    if out["database"] != "ok" or out["inngest"] != "ok":
        out["status"] = "degraded"
    return out


@app.post("/publications", status_code=202)
async def add_publication(body: PublicationIn) -> JobHandle:
    feed_url = str(body.feed_url)
    [event_id] = await inngest_client.send(
        inngest.Event(name=PUBLICATION_ADDED, data={"feed_url": feed_url})
    )
    await queries.create_job(await get_pool(), event_id, "publication", {"feed_url": feed_url})
    return JobHandle(event_id=event_id, trace_url=trace_url(event_id))


@app.post("/articles", status_code=202)
async def add_article(body: ArticleIn) -> JobHandle:
    """Ingest one article directly. Its host must belong to a publication you've added."""
    url = str(body.url)
    cid = canonical_id(url)
    [event_id] = await inngest_client.send(
        inngest.Event(name=ARTICLE_DISCOVERED, data={"url": url, "canonical_id": cid})
    )
    await queries.create_job(await get_pool(), event_id, "article", {"url": url}, [cid])
    return JobHandle(event_id=event_id, trace_url=trace_url(event_id))


@app.get("/jobs/{event_id}")
async def get_job(event_id: str) -> dict[str, Any]:
    row = await queries.get_job(await get_pool(), event_id)
    if row is None:
        raise HTTPException(404, f"no job for event {event_id}")
    return describe_job(row, await fetch_run_status(event_id))


@app.get("/search")
async def search(
    q: Annotated[str, Query(min_length=1, description="What to search for")],
    mode: Annotated[
        SearchMode, Query(description="sparse = BM25-style keywords, dense = vectors")
    ] = SearchMode.sparse,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    results = await (
        sparse.search(q, limit) if mode is SearchMode.sparse else dense.search(q, limit)
    )
    return {"query": q, "mode": mode, "results": results}
