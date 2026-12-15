"""Inngest functions served by the app at ``/api/inngest``."""

from kb.functions.ingest import ingest_article
from kb.functions.publication import add_publication

ALL_FUNCTIONS = [add_publication, ingest_article]

__all__ = ["ALL_FUNCTIONS", "add_publication", "ingest_article"]
