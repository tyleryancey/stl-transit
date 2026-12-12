"""Mirror fallback: what a host does when metrostlouis.org refuses it.

Metro's site answers some cloud hosts with HTTP 403. The static GTFS has a
public copy on Mobility Database; the realtime feeds have none.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import httpx
import pytest

from stl_transit.config import load_config
from stl_transit.core import service
from stl_transit.errors import FeedRefused, NetworkUnavailable
from stl_transit.io import http
from stl_transit.io.store import Store
from stl_transit.mcp import server

PRIMARY = "https://www.metrostlouis.org/Transit/google_transit.zip"
MIRROR = "https://files.mobilitydatabase.org/mdb-190/latest.zip"


def _refused(url: str) -> FeedRefused:
    return FeedRefused(f"HTTP 403 from www.metrostlouis.org for {url}.", url=url, status=403)


def _fake_fetch(responses: dict):
    calls: list[str] = []

    def fake(url, cfg, cache_dir=None, conditional=True, extra_headers=None):
        calls.append(url)
        outcome = responses[url]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return fake, calls


@pytest.fixture(autouse=True)
def _no_env_flag(monkeypatch):
    monkeypatch.delenv("STL_MIRROR_FALLBACK", raising=False)


def test_packaged_config_names_the_mirror():
    cfg = load_config()
    src = cfg.source("metro_gtfs")
    assert src.mirror == "mobility_database"
    assert cfg.mirror_url(src.mirror) == MIRROR
    for rt in ("metro_rt_trips", "metro_rt_vehicles", "metro_rt_alerts"):
        assert cfg.source(rt).mirror == ""


def test_http_4xx_is_a_structured_refusal_without_retries(monkeypatch):
    real_client = httpx.Client
    hits: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(str(request.url))
        return httpx.Response(403, request=request)

    monkeypatch.setattr(
        http.httpx, "Client",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )
    cfg = dataclasses.replace(load_config().http, min_interval_seconds=0)
    with pytest.raises(FeedRefused) as info:
        http.fetch(PRIMARY, cfg)
    assert isinstance(info.value, NetworkUnavailable)
    assert info.value.context["status"] == 403
    assert "mirror" in info.value.remedy
    assert hits == [PRIMARY]


def test_fallback_is_off_unless_asked(monkeypatch, tmp_path: Path):
    fake, calls = _fake_fetch({PRIMARY: _refused(PRIMARY)})
    monkeypatch.setattr(service.http, "fetch", fake)
    with pytest.raises(FeedRefused):
        service.snapshot_fetch("metro_gtfs", store=Store(root=tmp_path / "s"))
    assert calls == [PRIMARY]


def test_fallback_stores_the_mirror_copy_with_provenance(monkeypatch, tmp_path: Path,
                                                         mini_zip: Path):
    fake, calls = _fake_fetch({
        PRIMARY: _refused(PRIMARY),
        MIRROR: http.FetchResult(MIRROR, 200, mini_zip.read_bytes(), {"etag": '"m1"'}),
    })
    monkeypatch.setattr(service.http, "fetch", fake)
    store = Store(root=tmp_path / "s")

    out = service.snapshot_fetch("metro_gtfs", store=store, mirror_fallback=True)

    assert calls == [PRIMARY, MIRROR]
    assert out["ok"] and out["via_mirror"] == "mobility_database"
    assert any("mirror" in w for w in out["warnings"])
    manifest = store.get(out["snapshot_id"]).manifest
    assert manifest["source"] == "metro_gtfs"
    assert manifest["source_url"] == MIRROR
    assert manifest["primary_url"] == PRIMARY
    assert "403" in manifest["primary_error"]
    # A mirror copy is an ordinary metro_gtfs snapshot, so the import uses it.
    assert service.gtfs_import(store=store)["ok"]


def test_env_var_turns_the_fallback_on(monkeypatch, tmp_path: Path, mini_zip: Path):
    monkeypatch.setenv("STL_MIRROR_FALLBACK", "1")
    fake, calls = _fake_fetch({
        PRIMARY: _refused(PRIMARY),
        MIRROR: http.FetchResult(MIRROR, 200, mini_zip.read_bytes(), {}),
    })
    monkeypatch.setattr(service.http, "fetch", fake)
    out = service.snapshot_fetch("metro_gtfs", store=Store(root=tmp_path / "s"))
    assert out["via_mirror"] == "mobility_database"
    assert calls == [PRIMARY, MIRROR]


def test_realtime_feeds_have_no_mirror(monkeypatch, tmp_path: Path):
    rt = load_config().source("metro_rt_trips").url
    fake, calls = _fake_fetch({rt: _refused(rt)})
    monkeypatch.setattr(service.http, "fetch", fake)
    with pytest.raises(FeedRefused):
        service.snapshot_fetch("metro_rt_trips", store=Store(root=tmp_path / "s"),
                               mirror_fallback=True)
    assert calls == [rt]


def test_mcp_reports_the_refusal_with_a_remedy(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("STL_HOME", str(tmp_path / "home"))
    rt = load_config().source("metro_rt_alerts").url
    fake, _ = _fake_fetch({rt: _refused(rt)})
    monkeypatch.setattr(service.http, "fetch", fake)
    out = json.loads(server._call(service.snapshot_fetch, source="metro_rt_alerts"))
    assert out["ok"] is False
    assert out["error"]["code"] == "FEED_REFUSED"
    assert out["error"]["context"]["status"] == 403
