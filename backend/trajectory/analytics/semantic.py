"""Page embeddings for semantic progress, cached in the PageEmbedding table.

Every page uses the same representation: "<title>. <first 3 sentences of the intro>", taken from the
Wikipedia API. That is the same kind of summary the game shows for the target. Embeddings are computed
after the race, so they never affect measured execution time.
"""

from __future__ import annotations

import asyncio
import logging
from functools import lru_cache
from typing import Sequence

import httpx
import numpy as np
from sqlalchemy import select

from ..config import settings
from ..database.models import PageEmbedding
from ..database.session import SessionLocal

log = logging.getLogger("trajectory.semantic")
WIKI_API = "https://en.wikipedia.org/w/api.php"


class SemanticUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _model(name: str):  # type: ignore[no-untyped-def]
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:  # pragma: no cover
        raise SemanticUnavailable("sentence-transformers is not installed (pip install -e '.[semantic]')") from exc
    return SentenceTransformer(name)


async def fetch_intros(titles: Sequence[str]) -> dict[str, str]:
    """Fetch plain-text intro summaries for titles, 50 per request."""
    out: dict[str, str] = {}
    titles = list(dict.fromkeys(titles))
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": settings.http_user_agent}) as client:
        for i in range(0, len(titles), 20):  # exintro extracts are limited to 20 pages per request
            batch = titles[i : i + 20]
            r = await client.get(WIKI_API, params={
                "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                "prop": "extracts", "exintro": "1", "explaintext": "1", "exsentences": "3", "exlimit": "20",
                "titles": "|".join(batch),
            })
            r.raise_for_status()
            q = r.json().get("query", {})
            alias = {n["to"]: n["from"] for n in q.get("normalized", []) + q.get("redirects", [])}
            for page in q.get("pages", []):
                title = page.get("title", "")
                extract = page.get("extract") or ""
                out[title] = extract
                if title in alias:
                    out[alias[title]] = extract
    return {t: f"{t}. {out.get(t, '')}".strip() for t in titles}


async def embed_pages(titles: Sequence[str]) -> dict[str, np.ndarray]:
    model_name = settings.embedding_model
    titles = list(dict.fromkeys(titles))
    vectors: dict[str, np.ndarray] = {}
    async with SessionLocal() as db:
        rows = (await db.execute(select(PageEmbedding).where(PageEmbedding.model == model_name, PageEmbedding.title.in_(titles)))).scalars()
        for row in rows:
            vectors[row.title] = np.frombuffer(row.vector, dtype="<f4")
    missing = [t for t in titles if t not in vectors]
    if missing:
        texts = await fetch_intros(missing)
        loop = asyncio.get_running_loop()
        model = await loop.run_in_executor(None, _model, model_name)
        embs = await loop.run_in_executor(
            None, lambda: model.encode([texts[t] for t in missing], normalize_embeddings=True, show_progress_bar=False)
        )
        async with SessionLocal() as db:
            for t, e in zip(missing, embs):
                vec = np.asarray(e, dtype="<f4")
                vectors[t] = vec
                db.add(PageEmbedding(title=t, model=model_name, text=texts[t], vector=vec.tobytes()))
            try:
                await db.commit()
            except Exception:  # noqa: BLE001 (another analysis may have cached the same page concurrently)
                await db.rollback()
    return vectors


def similarity_series(path: Sequence[str], target: str, vectors: dict[str, np.ndarray]) -> list[float]:
    t = vectors[target]
    return [float(np.dot(vectors[p], t) / (np.linalg.norm(vectors[p]) * np.linalg.norm(t) or 1.0)) for p in path]
