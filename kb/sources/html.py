"""Fetch an article page and turn it into clean text plus metadata."""

import hashlib
import re
from typing import TypedDict

import httpx
from bs4 import BeautifulSoup, Tag

# Substack renders the post body in one of these; generic fallbacks follow.
_BODY_SELECTORS = (
    "div.available-content",
    "div.body.markup",
    "article",
    "main",
)
_DROP_TAGS = ("script", "style", "noscript", "svg", "form", "button", "nav", "footer", "iframe")
_BLOCK_TAGS = ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre")


class ParsedArticle(TypedDict):
    title: str | None
    author: str | None
    text: str
    content_hash: str


async def fetch_html(url: str, *, timeout: float, user_agent: str) -> str:
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=True, headers={"User-Agent": user_agent}
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text


def _meta(soup: BeautifulSoup, *keys: str) -> str | None:
    for key in keys:
        tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
        if isinstance(tag, Tag):
            content = tag.get("content")
            if isinstance(content, str) and content.strip():
                return content.strip()
    return None


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_html(html: str) -> ParsedArticle:
    soup = BeautifulSoup(html, "html.parser")

    title = _meta(soup, "og:title", "twitter:title")
    if not title:
        h1 = soup.find("h1")
        title = _clean(h1.get_text()) if h1 else None
    author = _meta(soup, "author", "article:author")

    body: Tag | None = None
    for selector in _BODY_SELECTORS:
        found = soup.select_one(selector)
        if found is not None:
            body = found
            break
    if body is None:
        body = soup.body or soup

    for tag in body.find_all(_DROP_TAGS):
        tag.decompose()

    # Only leaf blocks: an <li> or <blockquote> wrapping a <p> would otherwise
    # contribute its text twice.
    blocks = [
        _clean(el.get_text(" ")) for el in body.find_all(_BLOCK_TAGS) if not el.find(_BLOCK_TAGS)
    ]
    deduped: list[str] = []
    for p in (b for b in blocks if b):
        if not deduped or deduped[-1] != p:
            deduped.append(p)
    text = "\n\n".join(deduped) if deduped else _clean(body.get_text(" "))

    return ParsedArticle(
        title=title,
        author=author,
        text=text,
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )
