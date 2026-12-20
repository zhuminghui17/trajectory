"""Screenshot storage in a public Supabase Storage bucket.

Screenshots are always written to local disk first, so a race never waits on, or fails because
of, the upload. When SUPABASE_URL and SUPABASE_SECRET_KEY are set, each file is also uploaded to
the bucket in the background, and /media/screenshots/... redirects there when the local file is
gone (after a redeploy, or for experiments imported from another machine).

Object keys mirror the local layout: <experiment_id>/<run_id>/<name>.jpg in the bucket, which is
/media/screenshots/<experiment_id>/<run_id>/<name>.jpg in the API.
"""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import quote

import httpx

from .config import settings

log = logging.getLogger(__name__)
_pending: set[asyncio.Task[None]] = set()


def enabled() -> bool:
    return bool(settings.supabase_url and settings.supabase_secret_key)


def _headers() -> dict[str, str]:
    key = settings.supabase_secret_key or ""
    headers = {"apikey": key}
    # Legacy service_role keys are JWTs and also go in Authorization. New sb_secret_ keys must not:
    # the gateway accepts them only as `apikey`.
    if not key.startswith("sb_"):
        headers["Authorization"] = f"Bearer {key}"
    return headers


def public_url(key: str) -> str:
    return f"{settings.supabase_url}/storage/v1/object/public/{settings.screenshot_bucket}/{quote(key)}"


async def ensure_bucket() -> None:
    """Create the public bucket if it doesn't exist yet. Failures are logged, never raised."""
    if not enabled():
        return
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                f"{settings.supabase_url}/storage/v1/bucket", headers=_headers(),
                json={"id": settings.screenshot_bucket, "name": settings.screenshot_bucket, "public": True},
            )
        if r.status_code < 300:
            log.info("Created public storage bucket %r", settings.screenshot_bucket)
        elif "already exists" not in r.text.lower() and r.status_code != 409:
            log.warning("Could not create storage bucket %r: HTTP %s %s", settings.screenshot_bucket, r.status_code, r.text[:200])
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not reach Supabase Storage: %s", exc)


async def upload(key: str, data: bytes, content_type: str = "image/jpeg", client: httpx.AsyncClient | None = None) -> None:
    """Upload (or overwrite) one object. Raises on failure."""
    url = f"{settings.supabase_url}/storage/v1/object/{settings.screenshot_bucket}/{quote(key)}"
    headers = {**_headers(), "Content-Type": content_type, "x-upsert": "true", "Cache-Control": "max-age=31536000"}
    if client is None:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(url, headers=headers, content=data)
    else:
        r = await client.post(url, headers=headers, content=data)
    if r.status_code >= 300:
        raise RuntimeError(f"Supabase Storage HTTP {r.status_code}: {r.text[:200]}")


def upload_in_background(key: str, data: bytes) -> None:
    """Fire-and-forget upload used during races; errors are logged."""
    if not enabled():
        return

    async def _run() -> None:
        try:
            await upload(key, data)
        except Exception as exc:  # noqa: BLE001
            log.warning("Screenshot upload failed for %s: %s", key, exc)

    task = asyncio.create_task(_run())
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def delete_folders(folders: list[str]) -> int:
    """Delete every object directly under each folder (e.g. "<experiment_id>/<run_id>").

    Returns how many objects were deleted. Raises on failure.
    """
    if not enabled() or not folders:
        return 0
    base = f"{settings.supabase_url}/storage/v1/object"
    deleted = 0
    async with httpx.AsyncClient(timeout=30, headers=_headers()) as client:
        for folder in folders:
            while True:
                r = await client.post(f"{base}/list/{settings.screenshot_bucket}",
                                      json={"prefix": folder, "limit": 1000, "offset": 0})
                if r.status_code >= 300:
                    raise RuntimeError(f"Supabase Storage HTTP {r.status_code}: {r.text[:200]}")
                # Folders come back with a null id; only files are deleted.
                names = [f"{folder}/{o['name']}" for o in r.json() if o.get("id")]
                if not names:
                    break
                r = await client.request("DELETE", f"{base}/{settings.screenshot_bucket}", json={"prefixes": names})
                if r.status_code >= 300:
                    raise RuntimeError(f"Supabase Storage HTTP {r.status_code}: {r.text[:200]}")
                deleted += len(names)
                if len(names) < 1000:
                    break
    return deleted


async def drain(timeout: float = 30) -> None:
    """Wait for in-flight uploads (called on shutdown)."""
    if _pending:
        await asyncio.wait(list(_pending), timeout=timeout)
