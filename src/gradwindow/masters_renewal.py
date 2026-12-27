"""Recheck approved schedules and monitor expiring deadline-only sources."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone

from .deadline_followups import build_followups
from .http_client import DEFAULT_USER_AGENT, FetchedPage, fetch_page
from .io import read_json, write_json
from .masters_maintenance import load_published_dates, renewal_summary
from .paths import MASTERS_RENEWAL_PATH
from .schedule_renewal import run_schedule_checks


def _fetch_deadline_page(url: str) -> FetchedPage:
    # A failed check is retried on the next daily run.
    return fetch_page(url, user_agent=DEFAULT_USER_AGENT, timeout=15, attempts=1)


def run_renewal(today: date | None = None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    previous = read_json(MASTERS_RENEWAL_PATH, {})
    schedules = run_schedule_checks(today, previous.get("scheduleChecks"))
    # Re-evaluate trust after schedule checks so only genuinely expiring
    # schools join the watch. Previously tracked sources can outlive a deadline.
    published = load_published_dates(today)
    coverage = published.coverage_for(published.schools)
    followups = build_followups(
        published.deadlines,
        coverage["expiringWithin30Days"],
        previous.get("deadlineFollowUps", {}),
        today,
        _fetch_deadline_page,
        limit=24,
    )
    report = {
        "asOf": today.isoformat(),
        "scheduleChecks": schedules,
        "deadlineFollowUps": followups,
    }
    write_json(MASTERS_RENEWAL_PATH, report)
    return report


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(renewal_summary(run_renewal()), ensure_ascii=False))


if __name__ == "__main__":
    main()
