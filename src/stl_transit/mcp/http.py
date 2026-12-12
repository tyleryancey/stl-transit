"""Remote entry point: `stl-mcp-http` serves the tools over streamable HTTP.

The stdio server (`stl-mcp`) stays the full local surface. A shared HTTP
endpoint is different in one way that matters: whoever calls it chooses the
arguments, so any tool that takes a filesystem path becomes an arbitrary read
or write on the host. Those tools are left out of the remote server, and
`stl_support_diff_device` is replaced by a twin that accepts inline JSON only.
Every other tool is the same function the stdio server registers.

The remote server is built as a SEPARATE server object, never by removing tools
from `server.mcp`: the stdio surface and the CLI-to-MCP wiring test must not
change just because this module was imported.

Environment:
    PORT                listen port (Render and most hosts set it). Default 8000.
    HOST                bind address. Default 0.0.0.0.
    STL_MCP_PATH_TOKEN  optional secret path segment. When set, the endpoint is
                        /mcp/<token> and every other path is 404, so the full
                        URL works as the credential. Keep it out of public places.
    STL_HOME            snapshot store (see config.store_root).
"""

from __future__ import annotations

import os
from typing import Any

from ..core import service
from ..errors import StlError
from . import server as local

# Tools that read or write a caller-chosen filesystem path.
LOCAL_ONLY_TOOLS: tuple[str, ...] = (
    "stl_oracle_generate",   # spec_path (read) + out_dir (write)
    "stl_oracle_verify",     # fixtures_dir (read)
    "stl_bundle_size_report",  # compact_path (read)
    "stl_support_diff_device",  # accepts "a file path or inline JSON" -> replaced below
)

REMOTE_NOTE = """

REMOTE DEPLOYMENT. This is the hosted copy of the server. Tools that take a
filesystem path (stl_oracle_generate, stl_oracle_verify, stl_bundle_size_report)
exist only in the local stdio server, and stl_support_diff_device accepts inline
JSON only. Snapshots live on the host's disk and can disappear when it restarts;
if a tool reports no snapshot, call stl_snapshot_fetch first. Metro's website
can refuse requests from cloud hosts (error code FEED_REFUSED). The static
GTFS then comes from the Mobility Database mirror, but realtime feeds have no
mirror: if they are refused, say so plainly and answer from the schedule.
"""


def _is_inline_json(value: str) -> bool:
    return value.lstrip()[:1] in ("{", "[")


def _diff_device_inline(expected_json: str, actual_json: str) -> dict[str, Any]:
    if not (_is_inline_json(expected_json) and _is_inline_json(actual_json)):
        raise StlError(
            "The hosted server accepts inline JSON only, not file paths.",
            remedy="Paste the JSON itself (it starts with { or [). File paths work "
                   "with the local stl-mcp server.",
        )
    return service.support_diff_device(expected_json=expected_json, actual_json=actual_json)


async def stl_support_diff_device(expected_json: str, actual_json: str) -> str:
    """Diff what a device actually rendered against what it should have.

    Deliberately forgiving about the shape of `actual_json`: it accepts a bare
    list, several wrapper shapes, and differing key names, and reports what it
    assumed.

    Args:
        expected_json: inline JSON -- typically the output of stl_support_repro.
        actual_json: inline JSON captured from the device or pasted from a bug report.
    """
    return local._call(_diff_device_inline, expected_json=expected_json,
                       actual_json=actual_json)


def build_remote_server() -> Any:
    """A fresh server carrying every remote-safe tool from the stdio server."""
    remote = local._Server("stl_transit_mcp", instructions=local.INSTRUCTIONS + REMOTE_NOTE)
    for tool in local.mcp._tool_manager.list_tools():
        if tool.name in LOCAL_ONLY_TOOLS:
            continue
        remote.add_tool(tool.fn, name=tool.name, description=tool.description,
                        annotations=tool.annotations)
    remote.add_tool(stl_support_diff_device, name="stl_support_diff_device",
                    annotations=local.READ_ONLY)
    return remote


def endpoint_path(token: str | None = None) -> str:
    token = (os.environ.get("STL_MCP_PATH_TOKEN", "") if token is None else token).strip()
    return f"/mcp/{token}" if token else "/mcp"


def create_app(token: str | None = None) -> Any:
    """ASGI app: the MCP endpoint plus a plain-text page at / for health checks."""
    remote = build_remote_server()
    path = endpoint_path(token)

    try:
        from mcp.server.transport_security import TransportSecuritySettings
        # DNS-rebinding protection guards servers bound to localhost. This one is
        # public behind a host's proxy, whose Host header is the public name.
        security: Any = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    except ImportError:  # pragma: no cover - very old SDKs
        security = None

    try:  # mcp >= 2: options are arguments
        inner = remote.streamable_http_app(
            streamable_http_path=path, stateless_http=True, json_response=True,
            transport_security=security, host="0.0.0.0",
        )
    except TypeError:  # pragma: no cover - mcp 1.x FastMCP: options are settings
        remote.settings.streamable_http_path = path
        remote.settings.stateless_http = True
        remote.settings.json_response = True
        if security is not None and hasattr(remote.settings, "transport_security"):
            remote.settings.transport_security = security
        inner = remote.streamable_http_app()

    health = b"stl-transit MCP server. Add the connector URL to an MCP client.\n"

    async def app(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("path") in ("/", "/healthz"):
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
            await send({"type": "http.response.body", "body": health})
            return
        await inner(scope, receive, send)

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_level=os.environ.get("LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
