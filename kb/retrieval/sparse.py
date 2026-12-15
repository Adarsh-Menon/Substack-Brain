"""Sparse retrieval: Postgres full-text search over ``passages.tsv``.

Ranking uses ``ts_rank_cd`` (cover density, length-normalised) — a BM25-style
keyword score. No embeddings, no LLM, no Inngest.
"""

from typing import Any

from kb.db import queries
from kb.db.pool import get_pool


async def search(query: str, limit: int = 10) -> list[dict[str, Any]]:
    return await queries.search_passages_bm25(await get_pool(), query, limit)
