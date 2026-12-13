"""The hosted (streamable-HTTP) server: remote-safe surface and the path token."""

from __future__ import annotations

import json

from starlette.testclient import TestClient

from stl_transit.mcp import http as remote_http
from stl_transit.mcp import server as local

HEADERS = {
    "content-type": "application/json",
    "accept": "application/json, text/event-stream",
    "mcp-protocol-version": "2025-06-18",
}


def _rpc(client: TestClient, path: str, method: str, params: dict | None = None, rid: int = 1):
    body = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(path, headers=HEADERS, content=json.dumps(body))


def _initialize(client: TestClient, path: str) -> None:
    res = _rpc(client, path, "initialize", {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    })
    assert res.status_code == 200, res.text


def test_remote_surface_drops_path_tools_without_touching_stdio_surface():
    before = {t.name for t in local.mcp._tool_manager.list_tools()}
    remote = remote_http.build_remote_server()
    names = {t.name for t in remote._tool_manager.list_tools()}

    for name in ("stl_oracle_generate", "stl_oracle_verify", "stl_bundle_size_report"):
        assert name not in names
    assert "stl_support_diff_device" in names  # replaced, not dropped
    assert names == before - {"stl_oracle_generate", "stl_oracle_verify",
                              "stl_bundle_size_report"}
    # Building the remote server must not mutate the stdio server.
    assert {t.name for t in local.mcp._tool_manager.list_tools()} == before


def test_diff_device_rejects_file_paths_remotely(tmp_path):
    secret = tmp_path / "secret.json"
    secret.write_text('[{"route": "x"}]')
    out = json.loads(local._call(remote_http._diff_device_inline,
                                 expected_json=str(secret), actual_json="[]"))
    assert out["ok"] is False
    assert "inline JSON" in out["error"]["message"]


def test_token_path_serves_mcp_and_everything_else_is_404():
    app = remote_http.create_app(token="t0k3n")
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert _rpc(client, "/mcp", "tools/list").status_code == 404
        assert _rpc(client, "/mcp/wrong", "tools/list").status_code == 404

        _initialize(client, "/mcp/t0k3n")
        res = _rpc(client, "/mcp/t0k3n", "tools/list", {}, rid=2)
        assert res.status_code == 200, res.text
        names = {t["name"] for t in res.json()["result"]["tools"]}
        assert "stl_gtfs_departures" in names
        assert "stl_oracle_generate" not in names


def test_tool_call_round_trips_over_http():
    app = remote_http.create_app(token="")
    with TestClient(app) as client:
        _initialize(client, "/mcp")
        res = _rpc(client, "/mcp", "tools/call",
                   {"name": "stl_gtfs_service_day",
                    "arguments": {"timestamp": "2026-08-06T00:12:00"}}, rid=3)
        assert res.status_code == 200, res.text
        result = res.json()["result"]
        assert result.get("isError") in (None, False)
        payload = json.loads(result["content"][0]["text"])
        assert payload["ok"] is True
