"""The Claude plugin in plugin/: layout rules that plugin hosts enforce."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}/"


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_no_top_level_bin_directory():
    # claude.ai refuses an uploaded plugin that ships a top-level bin/: Claude
    # Code puts bin/ on PATH, and the admin approval screen does not show it.
    assert not (PLUGIN / "bin").exists()


def test_mcp_server_runs_a_launcher_inside_the_plugin():
    server = _load(PLUGIN / ".mcp.json")["mcpServers"]["stl-transit"]
    assert server["command"] == "sh"
    (launcher,) = server["args"]
    assert launcher.startswith(ROOT_VAR)
    script = PLUGIN / launcher[len(ROOT_VAR):]
    assert script.is_file()
    assert subprocess.run(["sh", "-n", str(script)]).returncode == 0


def test_plugin_and_marketplace_versions_agree():
    plugin = _load(PLUGIN / ".claude-plugin" / "plugin.json")
    market = _load(ROOT / ".claude-plugin" / "marketplace.json")
    (entry,) = [p for p in market["plugins"] if p["name"] == plugin["name"]]
    assert entry["version"] == plugin["version"]
