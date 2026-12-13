---
name: stl-transit-workflows
description: "Domain knowledge for working with Metro Transit St. Louis GTFS and GTFS-Realtime data through the stl-transit MCP server. Use when the user asks about St. Louis transit data, MetroBus or MetroLink schedules, stop numbers, departures, feed expiry, realtime delays, the golden-fixture oracle, or the Light Phone 3 transit tool. Also use when a departure query returns nothing, when a Kotlin port disagrees with the Python reference, when deciding what to bundle on-device, or when a scheduled feed check reports drift. Covers the traps that make transit data wrong in ways that look right.\n"
---

# Working with St. Louis transit data

The `stl-transit` MCP server exposes 45 tools over Metro Transit's GTFS static
feed, its three GTFS-Realtime feeds, and the pages on Metro's website that carry
data the feed does not. This skill is the domain knowledge that makes those tools
produce right answers instead of plausible ones.

## Start here, by question

| The question | The tool |
|---|---|
| Is anything wrong right now? | `stl_report_brief` — one call, and it names the next command |
| Did something break? | `stl_assert_run`, then `stl_assert_explain` on any failure |
| When does the next bus leave stop N? | `stl_gtfs_departures`, or `stl_rt_stop_arrivals` for realtime |
| Why did a rider see nothing? | `stl_support_explain_empty`, then `stl_support_repro` |
| What changed between two feeds? | `stl_diff_summary`; `stl_diff_stop_ids` for saved-stop survival |
| What does the app bundle? | `stl_bundle_fares`, `stl_bundle_holidays` |
| Anything else | `stl_gtfs_query` — read-only SQL, the escape hatch |

Do not guess at feed contents. `stl_gtfs_query` answers almost anything the named
tools do not, against tables named for the GTFS files without `.txt`: `agency`,
`stops`, `routes`, `trips`, `stop_times`, `calendar`, `calendar_dates`.

## Six traps that make transit data wrong

**1. An empty departure list usually means an expired feed, not an absent bus.**
Metro's GTFS covers only up to the next quarterly service change. Past
`feed_end_date` every query returns nothing, which looks identical to "no buses
tonight." Check `stl_gtfs_coverage` before interpreting any empty result, and
prefer `stl_support_explain_empty`, which walks the whole decision tree and names
the branch.

**2. GTFS times run past 24:00:00, and the extra hours belong to the previous
day.** A departure at 00:12 is normally encoded `24:12:00` on the *previous*
service date. Every departure result carries `service_date` and `gtfs_time`
beside the resolved local time for exactly this reason. When a time looks off by
a day, call `stl_gtfs_service_day` — it returns both candidate service dates with
the GTFS time each implies.

**3. A service day starts at noon-minus-twelve-hours, which is not midnight on
two days a year.** On US spring-forward the service day begins at 23:00 the
evening before; on fall-back, at 01:00. Every other day of the year the two
coincide, which is why implementations that get this wrong pass every test until
March. If a Kotlin port disagrees with the reference by exactly one hour, this is
why.

**4. The number on the bus stop sign is `stop_code`, and it is not `route_id`
shaped.** Run `stl_gtfs_stop_resolve` once and rely on its verdict. In the
current feed `stop_code` is populated on all 5,118 stops, unique, and five
digits. This matters more than it looks: the Light SDK exposes no usable location
API, so "stops near me" is not buildable and stop-number entry is the app's
entire input UX.

**5. Realtime `delay` is a signed int32 — negative means the bus is early.**
About 31% of the delay values in Metro's feed are negative, so this is the common
case. A decoder that reads it unsigned turns −180 into 18446744073709551436 and
then produces a departure time roughly 584 billion years out. `stl_rt_reference`
is the porting table and marks signedness explicitly; `stl_rt_wire` is the
byte-level ground truth to compare a hand-written decoder against.

**6. Fares and holiday schedules are not in the GTFS feed.** They live on
Metro's website and reach the app through `stl_web_capture` → `stl_bundle_fares`
/ `stl_bundle_holidays`. On a holiday **MetroBus runs Sunday service while
MetroLink runs Weekend service** — different concepts that coincide most of the
time. Never merge them; the tools keep them apart deliberately.

## When the Kotlin engine and the Python reference disagree

The Python side is the oracle. Work in this order:

1. `stl_oracle_explain` or `stl_oracle_cases` to see which case covers the
   disagreement and what failure mode it exists to pin down.
2. `stl_gtfs_service_day` on the disputed instant. Most disagreements are a
   service-date attribution, not a time calculation, and this makes the
   attribution visible.
3. `stl_support_repro` to reconstruct the exact expected screen, then
   `stl_support_diff_device` against whatever the device produced. The device
   diff is deliberately forgiving about key names and wrapper shapes.

An off-by-one-hour disagreement is trap 3. An off-by-one-day disagreement is
trap 2. A wildly wrong realtime prediction is trap 5.

## Interpreting the assumption suite

`stl_assert_run` reports three outcomes, not two. `skip` means the measurement
could not be taken — a stability check with no baseline snapshot has not been
performed, and reporting that as a pass would be a lie. Pass `baseline` with a
pinned snapshot id to unlock the stability assumptions, and capture web pages
first to unlock the `*_unchanged` ones.

Every result carries the **observed value** beside the threshold. Quote the
observed value when reporting a failure: "stop_code coverage 0.982 against a 0.99
threshold" tells the user how bad it is; "stop_code_present failed" does not.

One assumption, `no_fare_files`, watches for the feed getting *better* rather
than worse. It never fails a run.

## Being a good guest

Metro is a public agency whose infrastructure this tooling is an unpaid guest on,
and the licence is explicitly revocable. Fetch tools rate-limit themselves and
use conditional requests; web pages are capped at one fetch per day. Do not work
around those limits, and do not call `stl_snapshot_fetch` or `stl_web_capture`
repeatedly to "refresh" — an unchanged feed should cost a 304. Work from a stored
snapshot unless the user specifically wants new data.

The rider-alerts page carries `noarchive, nosnippet`. Treat it as
capture-for-reference, never as a live dependency; GTFS-RT alerts are the live
source.

## Exit codes, for scheduled runs

`0` ok · `1` error · `2` usage · `3` assertion violated · `4` drift detected ·
`5` network unavailable · `6` feed expired. Codes 3, 4 and 6 exist so
`stl assert run`, `stl web check`, `stl oracle verify` and `stl report brief` go
straight into cron or a GitHub Action without anyone parsing output.
