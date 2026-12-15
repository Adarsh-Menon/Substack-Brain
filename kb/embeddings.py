"""OpenAI embeddings, with every call's token usage written to ``costs``."""

from openai import AsyncOpenAI

from kb.config import get_settings
from kb.db import queries
from kb.db.pool import get_pool

# OpenAI accepts up to 2048 inputs per request; stay well below that.
_BATCH = 128


async def embed_texts(texts: list[str], *, purpose: str, ref: str | None) -> list[list[float]]:
    settings = get_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not set; embeddings cannot be computed")

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    vectors: list[list[float]] = []
    tokens = 0
    for i in range(0, len(texts), _BATCH):
        resp = await client.embeddings.create(
            model=settings.embedding_model,
            input=texts[i : i + _BATCH],
            dimensions=settings.embedding_dimensions,
        )
        vectors.extend(d.embedding for d in sorted(resp.data, key=lambda d: d.index))
        tokens += resp.usage.total_tokens

    await queries.log_cost(
        await get_pool(),
        provider="openai",
        model=settings.embedding_model,
        purpose=purpose,
        ref=ref,
        tokens=tokens,
        usd=tokens * settings.embedding_usd_per_mtok / 1_000_000,
    )
    return vectors
