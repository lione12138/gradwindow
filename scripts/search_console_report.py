"""Read 28-day Google Search Console web traffic windows for GradWindow.

Set GSC_ACCESS_TOKEN in the environment to a short-lived OAuth access token
with https://www.googleapis.com/auth/webmasters.readonly. Keep output private.

python scripts/search_console_report.py --start 2026-12-01 --start 2026-12-30

Dates are inclusive in Pacific time. CTR is a fraction. Google can omit days
with no data and suppress queries. Exit 1 indicates unconfirmed coverage.
Available totals and top rows are still shown for sparse periods.
See https://developers.google.com/webmaster-tools/v1/searchanalytics/query
"""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

PROPERTIES = ("sc-domain:gradwindow.com", "https://gradwindow.com/")
PACIFIC = ZoneInfo("America/Los_Angeles")


def metrics(row: dict) -> dict:
    values = {k: row[k] for k in ("clicks", "impressions", "ctr", "position")}
    if not all(math.isfinite(v) for v in values.values()):
        raise ValueError("Invalid metric")
    return values


def report_period(
    client: httpx.Client, site: str, start: date, today: date, limit: int
) -> dict:
    end = start + timedelta(days=27)
    dates = {"startDate": start.isoformat(), "endDate": end.isoformat()}
    if end >= today:
        return {**dates, "status": "period_not_finished"}

    url = (
        f"https://www.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}"
        "/searchAnalytics/query"
    )

    def query(dimension: str, size: int) -> list[dict]:
        body = {
            **dates,
            "type": "web",
            "dataState": "final",
            "dimensions": [dimension] if dimension else [],
            "aggregationType": "auto" if dimension == "page" else "byProperty",
            "rowLimit": size,
        }
        response = client.post(url, json=body)
        response.raise_for_status()
        return response.json().get("rows", [])

    days = {row["keys"][0] for row in query("date", 28)}
    missing = [
        day.isoformat()
        for day in (start + timedelta(days=i) for i in range(28))
        if day.isoformat() not in days
    ]
    # Query property totals independently. Top rows are not exhaustive.
    totals = query("", 1)
    if not totals:
        if days:
            raise ValueError("Missing property total for reported days")
        return {**dates, "status": "no_data", "missingDates": missing}
    result = {**dates, "status": "complete", "propertyTotals": metrics(totals[0])}
    if missing:
        # Missing dates may have zero traffic or not yet be final.
        result.update(status="missing_daily_rows", missingDates=missing)
    for key, dimension in (("topQueries", "query"), ("topPages", "page")):
        result[key] = [
            {dimension: row["keys"][0], **metrics(row)}
            for row in query(dimension, limit)
        ]
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=PROPERTIES, default=PROPERTIES[0])
    parser.add_argument(
        "--start",
        type=date.fromisoformat,
        required=True,
        action="append",
        help="First day of a 28-day period (YYYY-MM-DD). Repeat to compare periods.",
    )
    parser.add_argument("--limit", type=int, default=20, help="Top rows per dimension")
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 25_000:
        parser.error("--limit must be between 1 and 25000")
    token = os.environ.get("GSC_ACCESS_TOKEN", "").strip()
    if not token or not token.isascii() or not token.isprintable():
        parser.error("Set GSC_ACCESS_TOKEN with webmasters.readonly access")

    today = datetime.now(PACIFIC).date()
    try:
        with httpx.Client(
            headers={"Authorization": f"Bearer {token}"}, timeout=30
        ) as client:
            periods = [
                report_period(client, args.site, start, today, args.limit)
                for start in args.start
            ]
    except httpx.HTTPStatusError as exc:
        parser.error(f"Search Console returned HTTP {exc.response.status_code}")
    except httpx.HTTPError:
        parser.error("Unable to reach Search Console")
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError):
        parser.error("Invalid date or unexpected Search Console response")
    report = {
        "site": args.site,
        "type": "web",
        "dataState": "final",
        "timezone": PACIFIC.key,
        "asOf": today.isoformat(),
        "periods": periods,
    }
    print(json.dumps(report, indent=2))
    return int(any(p["status"] != "complete" for p in periods))


if __name__ == "__main__":
    raise SystemExit(main())
