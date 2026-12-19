"""Upload local screenshots to the Supabase bucket (one-time, for experiments run before storage was set up).

    cd backend
    uv run python -m trajectory.upload_screenshots                 # every local experiment
    uv run python -m trajectory.upload_screenshots 69e2d60fbe60    # only these experiments

Needs SUPABASE_URL and SUPABASE_SECRET_KEY (in the repo's .env or the shell). Re-running is safe:
existing objects are overwritten with the same bytes.
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from . import storage
from .config import settings


async def main(experiment_ids: list[str]) -> int:
    if not storage.enabled():
        print("Set SUPABASE_URL and SUPABASE_SECRET_KEY first (in .env or the shell).")
        return 1
    root = settings.screenshot_dir
    dirs = [root / e for e in experiment_ids] if experiment_ids else sorted(p for p in root.iterdir() if p.is_dir())
    files = [f for d in dirs if d.is_dir() for f in sorted(d.rglob("*.jpg"))]
    missing = [d.name for d in dirs if not d.is_dir()]
    if missing:
        print("No local screenshots for:", ", ".join(missing))
    if not files:
        print("Nothing to upload.")
        return 0 if not missing else 1

    await storage.ensure_bucket()
    print(f"Uploading {len(files)} screenshots ({sum(f.stat().st_size for f in files) / 1e6:.1f} MB) "
          f"to bucket '{settings.screenshot_bucket}'…")
    sem = asyncio.Semaphore(8)
    failures: list[str] = []
    done = 0

    async with httpx.AsyncClient(timeout=60) as client:
        async def one(path):  # type: ignore[no-untyped-def]
            nonlocal done
            key = path.relative_to(root).as_posix()
            async with sem:
                try:
                    await storage.upload(key, path.read_bytes(), client=client)
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"{key}: {exc}")
            done += 1
            if done % 50 == 0 or done == len(files):
                print(f"  {done}/{len(files)}")

        await asyncio.gather(*(one(f) for f in files))

    for f in failures[:10]:
        print("  failed:", f)
    print(f"Done: {len(files) - len(failures)} uploaded, {len(failures)} failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
