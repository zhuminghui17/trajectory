"""Supabase Storage helpers: auth headers per key type, public URLs, and the /media route."""

import pytest
from fastapi.testclient import TestClient

import trajectory.api.app as app_module
import trajectory.storage as storage
from trajectory.config import Settings


def _settings(monkeypatch: pytest.MonkeyPatch, tmp_path, **kw: object) -> Settings:  # type: ignore[no-untyped-def]
    s = Settings()
    object.__setattr__(s, "data_dir", tmp_path)
    for k, v in kw.items():
        object.__setattr__(s, k, v)
    monkeypatch.setattr(storage, "settings", s)
    monkeypatch.setattr(app_module, "settings", s)
    return s


def test_new_secret_keys_go_only_in_apikey(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    _settings(monkeypatch, tmp_path, supabase_url="https://p.supabase.co", supabase_secret_key="sb_secret_abc")
    assert storage._headers() == {"apikey": "sb_secret_abc"}


def test_legacy_jwt_keys_also_go_in_authorization(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    _settings(monkeypatch, tmp_path, supabase_url="https://p.supabase.co", supabase_secret_key="eyJhbGciOi.x.y")
    assert storage._headers()["Authorization"] == "Bearer eyJhbGciOi.x.y"


def test_media_route_serves_local_then_redirects(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    _settings(monkeypatch, tmp_path, supabase_url="https://p.supabase.co", supabase_secret_key="sb_secret_abc")
    shot = tmp_path / "screenshots" / "exp" / "run" / "hop-001.jpg"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"jpeg")
    (tmp_path / "secret.txt").write_text("not public")
    c = TestClient(app_module.app)
    assert c.get("/media/screenshots/exp/run/hop-001.jpg").content == b"jpeg"
    r = c.get("/media/screenshots/exp/run/hop-002.jpg", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "https://p.supabase.co/storage/v1/object/public/screenshots/exp/run/hop-002.jpg"
    assert c.get("/media/screenshots/..%2Fsecret.txt", follow_redirects=False).status_code == 404
    assert c.get("/media/secret.txt").status_code == 404


def test_media_route_404s_without_storage(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    _settings(monkeypatch, tmp_path, supabase_url=None, supabase_secret_key=None)
    assert TestClient(app_module.app).get("/media/screenshots/a/b/c.jpg", follow_redirects=False).status_code == 404


def test_delete_folders_lists_then_deletes_files(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import asyncio
    import json

    import httpx

    _settings(monkeypatch, tmp_path, supabase_url="https://p.supabase.co", supabase_secret_key="sb_secret_abc")
    calls: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        calls.append((request.method, request.url.path, body))
        if request.url.path.endswith("/object/list/screenshots"):
            return httpx.Response(200, json=[{"name": "hop-000.jpg", "id": "1"}, {"name": "sub", "id": None}])
        return httpx.Response(200, json=[])

    real = httpx.AsyncClient
    monkeypatch.setattr(storage.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert asyncio.run(storage.delete_folders(["exp/run"])) == 1
    assert calls[0] == ("POST", "/storage/v1/object/list/screenshots", {"prefix": "exp/run", "limit": 1000, "offset": 0})
    assert calls[1] == ("DELETE", "/storage/v1/object/screenshots", {"prefixes": ["exp/run/hop-000.jpg"]})
