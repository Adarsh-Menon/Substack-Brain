"""Dense retrieval: embed the query, then cosine similarity via pgvector."""

from typing import Any

from kb.db import queries
from kb.db.pool import get_pool
from kb.embeddings import embed_texts


async def search(query: str, limit: int = 10) -> list[dict[str, Any]]:
    [vector] = await embed_texts([query], purpose="query", ref=query[:200])
    return await queries.search_passages_dense(await get_pool(), vector, limit)
