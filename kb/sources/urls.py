"""URL helpers: canonical ids for dedup, and host extraction for the allowlist."""

from urllib.parse import urlsplit, urlunsplit


def host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def canonical_id(url: str) -> str:
    """Normalise an article URL so the same post always maps to one id.

    Lower-cases scheme and host, drops ``www.``, query params (``?utm_source=…``),
    fragments and trailing slashes. ``http`` and ``https`` collapse together.
    """
    parts = urlsplit(url.strip())
    host = host_of(url)
    if not host:
        raise ValueError(f"not an absolute URL: {url!r}")
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    path = parts.path.rstrip("/")
    return urlunsplit(("https", host + port, path, "", ""))
