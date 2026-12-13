# stl-transit plugin

Connects Claude to the `stl-transit` developer tooling: 45 tools over Metro
Transit St. Louis GTFS, its three GTFS-Realtime feeds, and the pages on Metro's
website carrying data the feed does not (fares, holiday service).

Built for developing the Light Phone 3 St. Louis transit tool.

## What's in it

| Component | What it does |
|---|---|
| MCP server | 45 tools: feed inspection, departures, realtime, assumption suite, snapshot diffing, web capture, ship artifacts, golden-fixture oracle, support repro |
| Skill | `stl-transit-workflows` — the domain traps that make transit data wrong in ways that look right, and which tool answers which question |

## How the server starts

`.mcp.json` runs `scripts/start-mcp.sh` with `sh`, a small launcher that picks
the first of:

1. **A local checkout with a venv** — `$STL_TRANSIT_REPO`, else
   `~/Projects/stl-transit/.venv/bin/stl-mcp`. Snapshots stay next to the code
   (`STL_HOME` defaults to the checkout), exactly as before.
2. **uvx straight from GitHub** — `uvx --from git+https://github.com/tyleryancey/stl-transit stl-mcp`.
   No clone and no absolute paths, so the same plugin works on any Mac or Linux
   machine with [uv](https://docs.astral.sh/uv/), cloud sessions included.
   Pin a version with `STL_TRANSIT_REF` (a tag, branch or commit).

Versions up to 0.2.1 hard-coded `/Users/tyleryancey/Projects/...` and failed to
start anywhere else (`ENOENT` in cloud sessions). 0.3.0 fixes that. 0.3.1 moves
the launcher from `bin/` to `scripts/`, because claude.ai refuses uploaded
plugins that ship a top-level `bin/` directory.

Requires Python 3.12+. No API keys — every source is public and unauthenticated.
In a cloud session the server starts, but fetching data also needs
`www.metrostlouis.org` in the environment's allowed hosts. The hosted connector
(see the repo README, "Hosted server") avoids that.

## First data

The tools read from a local snapshot store, which starts empty:

```bash
stl snapshot fetch metro_gtfs      # ~3.5 MB zip
stl gtfs import                    # build the SQLite index
stl rt fetch --entity trip_updates
```

Or just ask Claude to call `stl_snapshot_fetch`. Then ask "what's the state of
the STL transit feed?" — it should reach for `stl_report_brief`.

## Where the data comes from

Metro's data is licensed non-exclusively, limited, and **revocably**, with no
trademark use permitted: <https://www.metrostlouis.org/developer-resources/>

The HTTP layer sends an identifying User-Agent, uses conditional requests,
rate-limits per host, and caps web-page fetches at one per day. The skill tells
Claude not to work around those limits.
