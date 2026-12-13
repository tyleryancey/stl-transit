#!/bin/sh
# Start the stl-transit MCP server on stdio, wherever this plugin is installed.
#
# 1. A local checkout with a venv ($STL_TRANSIT_REPO, else ~/Projects/stl-transit):
#    same behaviour as before, with snapshots kept next to the code.
# 2. Otherwise run the package straight from GitHub with uvx: no clone, no
#    absolute paths, works on any Mac or Linux box (including cloud sessions)
#    that has uv. Snapshots then live in ~/.local/share/stl-transit.
#
# .mcp.json runs this file with sh. It lives in scripts/, not bin/: claude.ai
# refuses uploaded plugins that ship a top-level bin/ directory.
set -eu

for repo in "${STL_TRANSIT_REPO:-}" "$HOME/Projects/stl-transit"; do
  if [ -n "$repo" ] && [ -x "$repo/.venv/bin/stl-mcp" ]; then
    STL_HOME="${STL_HOME:-$repo}"
    export STL_HOME
    exec "$repo/.venv/bin/stl-mcp"
  fi
done

found_uvx=$(command -v uvx 2>/dev/null || true)
for uvx in "$found_uvx" "$HOME/.local/bin/uvx" "$HOME/.cargo/bin/uvx" /opt/homebrew/bin/uvx /usr/local/bin/uvx; do
  if [ -n "$uvx" ] && [ -x "$uvx" ]; then
    exec "$uvx" --quiet --from "git+https://github.com/tyleryancey/stl-transit${STL_TRANSIT_REF:+@$STL_TRANSIT_REF}" stl-mcp
  fi
done

echo "stl-transit: found neither a checkout at ~/Projects/stl-transit (with .venv) nor uvx." >&2
echo "Install uv (https://docs.astral.sh/uv/) or clone the repo and create its .venv." >&2
exit 127
