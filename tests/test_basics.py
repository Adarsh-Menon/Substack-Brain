"""Fast tests that need no Docker, no network and no API keys."""

import pytest

from kb.jobs import describe_job, job_status, open_failures
from kb.sources.chunking import chunk_text
from kb.sources.feed import parse_feed
from kb.sources.html import parse_html
from kb.sources.urls import canonical_id, host_of

# --- chunking ---------------------------------------------------------------


def test_chunk_toy_example_from_guide() -> None:
    text = "the quick brown fox jumps over the lazy dog while the cat watches"
    chunks = chunk_text(text, chunk_size=43, chunk_overlap=17)
    assert chunks[0] == "the quick brown fox jumps over the lazy dog"
    assert chunks[1].startswith("over the lazy dog")
    assert chunks[-1].endswith("cat watches")


def test_chunks_respect_size_and_never_split_words() -> None:
    words = [f"word{i}" for i in range(500)]
    text = " ".join(words)
    chunks = chunk_text(text, chunk_size=100, chunk_overlap=20)
    assert all(len(c) <= 100 for c in chunks)
    for c in chunks:
        assert all(w in words for w in c.split())


def test_chunks_overlap_and_cover_everything() -> None:
    text = " ".join(f"w{i}" for i in range(400))
    chunks = chunk_text(text, chunk_size=120, chunk_overlap=30)
    for a, b in zip(chunks, chunks[1:], strict=False):
        assert a.split()[-1] in b.split()  # consecutive chunks share words
    seen = {w for c in chunks for w in c.split()}
    assert seen == set(text.split())


def test_chunk_edge_cases() -> None:
    assert chunk_text("", 100, 10) == []
    assert chunk_text("   \n ", 100, 10) == []
    assert chunk_text("short text", 100, 10) == ["short text"]
    long_word = "x" * 50
    assert chunk_text(long_word, 10, 2) == [long_word]  # one word is never split
    with pytest.raises(ValueError):
        chunk_text("a", 10, 10)


# --- URLs -------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://theneuralmaze.com/p/some-post",
        "https://theneuralmaze.com/p/some-post/",
        "http://www.theneuralmaze.com/p/some-post?utm_source=rss#comments",
        "HTTPS://TheNeuralMaze.com/p/some-post",
    ],
)
def test_canonical_id_dedupes_variants(url: str) -> None:
    assert canonical_id(url) == "https://theneuralmaze.com/p/some-post"


def test_canonical_id_rejects_relative() -> None:
    with pytest.raises(ValueError):
        canonical_id("/p/some-post")


def test_host_of() -> None:
    assert host_of("https://www.Example.com:8443/x") == "example.com"


# --- feed + HTML parsing ----------------------------------------------------

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel>
  <title>The Neural Maze</title>
  <link>https://theneuralmaze.com</link>
  <item><title>Old</title><link>https://theneuralmaze.com/p/old</link>
    <pubDate>Mon, 01 Jan 2024 10:00:00 GMT</pubDate></item>
  <item><title>New</title><link>https://theneuralmaze.com/p/new?utm=x</link>
    <dc:creator>Jane Doe</dc:creator>
    <pubDate>Wed, 01 May 2024 10:00:00 GMT</pubDate></item>
  <item><title>Middle</title><link>https://theneuralmaze.com/p/middle/</link>
    <pubDate>Fri, 01 Mar 2024 10:00:00 GMT</pubDate></item>
</channel>
</rss>"""


def test_parse_feed_orders_newest_first_and_limits() -> None:
    info = parse_feed(FEED, "https://theneuralmaze.com/feed", limit=2)
    assert info["name"] == "The Neural Maze"
    assert info["slug"] == "theneuralmaze"
    assert info["homepage"] == "https://theneuralmaze.com"
    assert [e["title"] for e in info["entries"]] == ["New", "Middle"]
    assert info["entries"][0]["canonical_id"] == "https://theneuralmaze.com/p/new"
    assert info["entries"][0]["author"] == "Jane Doe"
    assert info["entries"][0]["published_at"] == "2024-05-01T10:00:00+00:00"


HTML = """<html><head>
<meta property="og:title" content="Agents, Explained">
<meta name="author" content="Jane Doe">
<script>var x = 1;</script></head>
<body><nav>Home | Archive</nav>
<div class="available-content"><div class="body markup">
  <h2>Intro</h2>
  <p>Agents   are loops.</p>
  <ul><li><p>Tools</p></li><li>Memory</li></ul>
  <blockquote><p>Quote here.</p></blockquote>
  <button>Subscribe</button>
</div></div>
<footer>footer text</footer></body></html>"""


def test_parse_html_extracts_clean_body() -> None:
    parsed = parse_html(HTML)
    assert parsed["title"] == "Agents, Explained"
    assert parsed["author"] == "Jane Doe"
    assert parsed["text"] == "Intro\n\nAgents are loops.\n\nTools\n\nMemory\n\nQuote here."
    assert len(parsed["content_hash"]) == 64


# --- job status -------------------------------------------------------------


def test_job_status_transitions() -> None:
    assert job_status(None, 0, [], None) == "queued"
    assert job_status(None, 0, [], "Running") == "running"
    assert job_status(None, 0, [], "Failed") == "failed"
    assert job_status(5, 3, [], "Completed") == "running"
    assert job_status(5, 5, [], "Completed") == "completed"
    assert job_status(5, 4, [{"canonical_id": "x"}], "Completed") == "failed"
    assert job_status(0, 0, [], "Completed") == "completed"  # nothing new in feed


def test_open_failures_drops_recovered_and_duplicates() -> None:
    failures = [
        {"canonical_id": "a", "error": "first"},
        {"canonical_id": "a", "error": "second"},
        {"canonical_id": "b", "error": "fixed later"},
    ]
    assert open_failures(failures, ["b"]) == [{"canonical_id": "a", "error": "second"}]


def test_describe_job_shape() -> None:
    row = {
        "event_id": "01ABC",
        "kind": "publication",
        "canonical_ids": ["a", "b"],
        "articles_done": 2,
        "done_ids": ["a", "b"],
        "failures": [],
    }
    out = describe_job(row, "Completed")
    assert out["status"] == "completed"
    assert out["articles_done"] == 2 and out["articles_total"] == 2
    assert out["trace_url"].endswith("/event/01ABC")


# --- app wiring -------------------------------------------------------------


def test_app_routes_and_functions_registered() -> None:
    from kb.functions import ALL_FUNCTIONS
    from kb.main import app

    paths = {getattr(r, "path", "") for r in app.routes}
    assert {"/health", "/publications", "/articles", "/jobs/{event_id}", "/search"} <= paths
    assert "/api/inngest" in paths
    assert {f.local_id for f in ALL_FUNCTIONS} == {"add-publication", "ingest-article"}
