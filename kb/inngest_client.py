"""The single Inngest client shared by the API and every function."""

import logging

import inngest

from kb.config import get_settings

_settings = get_settings()

inngest_client = inngest.Inngest(
    app_id=_settings.inngest_app_id,
    is_production=not _settings.inngest_dev,
    # In dev mode, point both APIs at the local dev server explicitly so the app
    # behaves the same whether or not INNGEST_DEV is exported in the shell.
    api_base_url=_settings.inngest_base_url if _settings.inngest_dev else None,
    event_api_base_url=_settings.inngest_base_url if _settings.inngest_dev else None,
    logger=logging.getLogger("kb.inngest"),
)

# Event names — the contract between producers and consumers.
PUBLICATION_ADDED = "kb/publication.added"
ARTICLE_DISCOVERED = "kb/article.discovered"
ARTICLE_INGESTED = "kb/article.ingested"
