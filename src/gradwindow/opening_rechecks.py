"""Revisit proposed opening dates on reviewed university pages, without publishing."""

import argparse
from datetime import date, datetime, timezone
from pathlib import Path

from .content import evidence_matches_target_dates
from .io import read_json, write_json
from .masters_maintenance import load_published_dates
from .monitor import check_university
from .paths import OPS_DIR
from .shared_openings import _official


def review_openings(proposals, deadlines, schools, today, *, check=check_university):
    """Accept only IDs of existing reviewed deadlines. No URL comes from a proposal."""
    known = {row["id"]: row for row in deadlines}
    domains = {s["id"]: s["officialDomains"] for s in schools}
    work = {}
    if len(proposals) > 30:
        raise ValueError("Check at most 30 dates at a time")
    for key, value in proposals.items():
        row = known.get(key)
        if not row:
            continue  # already replaced by a full application period
        end = date.fromisoformat(row["closesAt"])
        if end < today or (end == today and row.get("deadlineSemantics") == "before"):
            continue
        url = row["sourceUrl"]
        if isinstance(value, dict):
            index = value.get("evidenceIndex")
            evidence = row.get("evidence", [])
            if (
                set(value) != {"opensAt", "evidenceIndex"}
                or type(index) is not int
                or not 0 <= index < len(evidence)
                or not evidence[index].get("excerpt", "").strip()
            ):
                raise ValueError(f"Invalid reviewed evidence for {key}")
            url = evidence[index]["sourceUrl"]
            value = value["opensAt"]
        start = date.fromisoformat(value)
        if start >= end or not _official(url, domains[row["universityId"]]):
            raise ValueError(f"Invalid opening check: {key}")
        work.setdefault(url, {})[key] = [start.isoformat(), end.isoformat()]
    results = {}
    for url, pairs in work.items():
        dates = sorted({day for pair in pairs.values() for day in pair})
        receipt = check({"homepageUrl": url, "evidenceDates": dates}, None, True)
        context = receipt.pop("evidenceContext", {})
        excerpt = context.get("excerpt", "")
        complete = (
            receipt.get("url") == url
            and receipt.get("status") == "ok"
            and receipt.get("httpStatus") == 200
            and not receipt.get("truncated")
            and bool(receipt.get("contentHash"))
        )
        for key, pair in pairs.items():
            results[key] = {
                "sourceUrl": url,
                "dates": pair,
                "status": (
                    "review"
                    if evidence_matches_target_dates(excerpt, pair)
                    else "check-text"
                )
                if complete
                else "unavailable",
                "excerpt": excerpt if complete else "",
                "monitor": receipt,
            }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    published = load_published_dates(today)
    checks = review_openings(
        read_json(OPS_DIR / "opening-date-rechecks.json"),
        published.deadlines,
        published.universities,
        today,
    )
    write_json(args.output, {"asOf": today.isoformat(), "checks": checks})
    for key, row in checks.items():
        print(key, row["status"])


if __name__ == "__main__":
    main()
