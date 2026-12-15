"""Turn a ``jobs`` row plus Inngest's run status into one answer for ``GET /jobs``."""

from typing import Any

import httpx

from kb.config import get_settings


def trace_url(event_id: str) -> str:
    return f"{get_settings().inngest_ui_url.rstrip('/')}/event/{event_id}"


async def fetch_run_status(event_id: str) -> str | None:
    """Status of the run the event triggered: Running / Completed / Failed / Cancelled."""
    url = f"{get_settings().inngest_base_url.rstrip('/')}/v1/events/{event_id}/runs"
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            runs = resp.json().get("data") or []
    except (httpx.HTTPError, ValueError):
        return None
    return str(runs[0].get("status")) if runs else None


def open_failures(failures: list[dict[str, Any]], done_ids: list[str]) -> list[dict[str, Any]]:
    """Failures that still matter: drop articles that have since been stored,
    and keep only the latest failure per article."""
    done = set(done_ids)
    latest: dict[str, dict[str, Any]] = {}
    for f in failures:
        key = str(f.get("canonical_id") or f.get("url") or len(latest))
        if key not in done:
            latest[key] = f
    return list(latest.values())


def job_status(
    total: int | None, done: int, failures: list[dict[str, Any]], run_status: str | None
) -> str:
    if total is None:
        # add-publication hasn't recorded which articles it covers yet.
        if run_status in ("Failed", "Cancelled"):
            return "failed"
        return "queued" if run_status is None else "running"
    if done >= total:
        return "completed"
    if failures and done + len(failures) >= total:
        return "failed"
    return "running"


def describe_job(row: dict[str, Any], run_status: str | None) -> dict[str, Any]:
    ids: list[str] | None = row.get("canonical_ids")
    total = len(ids) if ids is not None else None
    done = int(row.get("articles_done") or 0)
    failures = open_failures(list(row.get("failures") or []), list(row.get("done_ids") or []))
    return {
        "status": job_status(total, done, failures, run_status),
        "kind": row.get("kind"),
        "articles_done": done,
        "articles_total": total,
        "run_status": run_status,
        "failures": failures,
        "trace_url": trace_url(str(row["event_id"])),
    }
