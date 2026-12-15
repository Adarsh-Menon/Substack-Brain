"""Substack Brain — durable ingestion and retrieval for Substack newsletters.

Pipeline (Part-01)::

    POST /publications ─▶ kb/publication.added ─▶ add-publication
                                                   (fetch feed, upsert publication,
                                                    fan out articles not yet stored)
                                                          │
                                                          ▼  kb/article.discovered (×N)
    POST /articles ─────────────────────────────▶ ingest-article
                                                   check-allowlist → fetch-html → parse
                                                   → chunk → embed → persist → emit
                                                          │
                                                          ▼
                                                   kb/article.ingested

Layout:

- ``kb.main``        FastAPI app: ``/health``, ``/publications``, ``/articles``,
                     ``/jobs/{event_id}``, ``/search``, and the Inngest endpoint
                     at ``/api/inngest``.
- ``kb.config``      Settings loaded from the environment / ``.env``.
- ``kb.functions``   Inngest functions (``add-publication``, ``ingest-article``).
- ``kb.sources``     Feed parsing, URL canonicalisation, HTML cleaning, chunking.
- ``kb.embeddings``  OpenAI embedding client with cost logging.
- ``kb.retrieval``   Sparse (Postgres full-text, BM25-style) and dense (pgvector) search.
- ``kb.db``          Connection pool, migrations and every SQL query.

Postgres owns all state (articles, passages + embeddings, jobs, costs);
Inngest owns orchestration (durable steps, retries, fan-out).
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("substack-brain")
except PackageNotFoundError:  # running from a source checkout without install
    __version__ = "0.0.0+local"

__all__ = ["__version__"]
