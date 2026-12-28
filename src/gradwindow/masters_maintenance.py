"""Read-only maintenance snapshot of the master's data in a checkout."""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .catalogue_reviews import catalogue_reviews
from .course_policy import CourseRule, course_rules, policy_scope
from .deadline_review import review_queue
from .frontend import _application_status
from .io import read_json, write_json
from .opening_leads import daily_pages, scan_pages
from .opening_watches import check_reviewed_passages, check_watches
from .paths import (
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    MASTERS_RENEWAL_PATH,
    PROGRAMME_ADAPTER_HEALTH_PATH,
    PROGRAMME_CATALOG_STATE_PATH,
    PROGRAMS_PATH,
    REFRESH_STATUS_PATH,
    REVIEW_QUEUE_PATH,
    UNIVERSITIES_PATH,
)
from .programme_guidance import GUIDANCE_PATH
from .published_data_audit import audit_published_data
from .review_cycle import workload
from .reviewed_deadlines import deadline_only_records, load_reviewed_deadlines
from .shared_openings import notice_searches, opening_groups
from .verified_sources import load_checks
from .window_reviews import reviewed_replacements, window_reviews

STALE_AFTER = timedelta(hours=48)
FULL_WINDOW_TARGET_PERCENT = 85
CURRENT_WINDOW_TARGET_PERCENT = 90
OFFICIAL_DATE_TARGET_PERCENT = 95


def full_refresh_status(refresh: dict, now: datetime) -> dict:
    # Page checks can be published even when the full data refresh failed.
    value = refresh.get("lastSuccessfulMonitoringRun")
    if not value:
        return {"status": "missing", "lastRun": None}
    try:
        last = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if last.tzinfo is None or last > now:
            raise ValueError("invalid full refresh timestamp")
    except ValueError:
        return {"status": "invalid", "lastRun": None}
    return {
        "status": "stale" if now - last > STALE_AFTER else "current",
        "lastRun": last.astimezone(timezone.utc).isoformat(),
    }


def _last_day(record: dict) -> date:
    day = date.fromisoformat(record["closesAt"])
    return (
        day - timedelta(days=1) if record.get("deadlineSemantics") == "before" else day
    )


def coverage(
    schools: set[str],
    health: dict,
    applications: list[dict],
    trust: dict,
    deadlines: list[dict],
    today: date,
) -> dict:
    """Count at school and window level. A group window is never a programme count."""
    healthy = {
        uid for uid in schools if health.get(uid, {}).get("healthStatus") == "ok"
    }
    excluded: Counter[str] = Counter()
    usable: Counter[str] = Counter()
    opened: Counter[str] = Counter()
    last_days: dict[str, date] = {}
    for item in applications:
        uid = item["universityId"]
        if uid not in schools:
            continue
        status = _application_status(item, today)
        if status == "closed":
            continue
        state = trust.get(item["id"], "current")
        if state != "current":
            excluded[state] += 1
            continue
        usable[uid] += 1
        last_days[uid] = max(last_days.get(uid, today), _last_day(item))
        if status == "open":
            opened[uid] += 1
    # A later standalone deadline can maintain date coverage even when
    # every complete period at the school has expired.
    last_full_days = last_days.copy()
    reviewed: Counter[str] = Counter()
    horizon = today + timedelta(days=30)
    later_deadlines: Counter[str] = Counter()
    for item in deadlines:
        uid = item["universityId"]
        if uid not in schools or (day := _last_day(item)) < today:
            continue
        reviewed[uid] += 1
        last_days[uid] = max(last_days.get(uid, today), day)
        if day >= horizon and last_full_days.get(uid, date.min) < horizon:
            later_deadlines[uid] += 1

    # First preserve schools about to lose their last full period. Then
    # surface deadline-only schools with the most viable opening checks.
    def opening_priority(uid):
        return last_full_days.get(uid, date.max), -later_deadlines[uid], uid

    def expiring(days):
        return [
            {"universityId": uid, "lastSubmissionDay": day.isoformat()}
            for day, uid in sorted((day, uid) for uid, day in days.items())
            if day <= horizon
        ]

    return {
        "schools": len(schools),
        "healthyAdapters": len(healthy),
        "healthyWithoutCurrentWindows": sorted(healthy - usable.keys()),
        "schoolsWithUsableWindows": len(usable),
        "usableWindows": usable.total(),
        "schoolsWithOpenWindows": len(opened),
        "openWindows": opened.total(),
        "excludedWindows": dict(sorted(excluded.items())),
        "reviewedDeadlines": reviewed.total(),
        "schoolsWithReviewedDeadlines": len(reviewed),
        "schoolsWithBoth": len(usable.keys() & reviewed.keys()),
        "schoolsWithWindowsOnly": len(usable.keys() - reviewed.keys()),
        "schoolsWithDeadlinesOnly": len(reviewed.keys() - usable.keys()),
        "schoolsWithAnyDate": len(last_days),
        "schoolsWithoutDates": sorted(schools - last_days.keys()),
        "expiringWithin30Days": expiring(last_days),
        "fullWindowsExpiringWithin30Days": expiring(last_full_days),
        "openingReviewPriorities": [
            {
                "universityId": uid,
                "lastFullSubmissionDay": (
                    last_full_days[uid].isoformat() if uid in last_full_days else None
                ),
                "deadlinesAtHorizon": later_deadlines[uid],
                "lastSubmissionDay": last_days[uid].isoformat(),
            }
            for uid in sorted(later_deadlines, key=opening_priority)
        ],
    }


def opening_sources(stats, deadlines, today, *, expiring):
    """Group dates surviving the horizon by school and page for one coverage gap."""
    horizon = today + timedelta(days=30)
    schools = {
        item["universityId"]: defaultdict(set)
        for item in stats["openingReviewPriorities"]
        if bool(item["lastFullSubmissionDay"]) == expiring
    }
    for record in deadlines:
        uid = record["universityId"]
        if uid in schools and _last_day(record) >= horizon and record.get("sourceUrl"):
            schools[uid][record["sourceUrl"]].add(record["id"])
    return [
        {"universityId": uid, "sourceUrl": url, "deadlineIds": sorted(ids)}
        for uid, pages in schools.items()
        for url, ids in sorted(pages.items())
    ]


def coverage_outlook(stats: dict, today: date, *, full_windows: bool = False) -> dict:
    """Expire each school's last usable date once, assuming no other changes."""
    through = (today + timedelta(days=30)).isoformat()
    if full_windows:
        remaining = stats["schoolsWithUsableWindows"]
        expiries = stats["fullWindowsExpiringWithin30Days"]
        percent = FULL_WINDOW_TARGET_PERCENT
    else:
        remaining = stats["schoolsWithAnyDate"]
        expiries = stats["expiringWithin30Days"]
        percent = OFFICIAL_DATE_TARGET_PERCENT
    target = (stats["schools"] * percent + 99) // 100
    initial = remaining
    losses = []
    # A school is still covered on its last submission day.
    counts = Counter(
        s["lastSubmissionDay"] for s in expiries if s["lastSubmissionDay"] < through
    )
    for day, count in sorted(counts.items()):
        effective = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        remaining -= count
        losses.append({"date": effective, "schoolsLost": count, "remaining": remaining})

    def first_below(limit):
        if initial < limit:
            return today.isoformat()
        return next((r["date"] for r in losses if r["remaining"] < limit), None)

    result = {
        "targetSchools": target,
        "through": through,
        "schoolsAfter30Days": remaining,
        "firstDayBelowTarget": first_below(target),
        "additionalSchoolsNeeded": max(0, target - remaining),
        "losses": losses,
    }
    if full_windows:
        current_target = (stats["schools"] * CURRENT_WINDOW_TARGET_PERCENT + 99) // 100
        result["currentTargetSchools"] = current_target
        result["additionalSchoolsNeededNow"] = max(0, current_target - initial)
        # A new school with a period that survives the horizon contributes
        # to both targets. Adding the gaps would count it twice.
        result["minimumDurableAdditions"] = max(
            result["additionalSchoolsNeededNow"], result["additionalSchoolsNeeded"]
        )
        result["firstDayBelowCurrentTarget"] = first_below(current_target)
    return result


def _group_key(item: dict) -> tuple[str, str, str]:
    url = item.get("url") or ""
    if url and item["type"] in {"window-source-change", "content-change"}:
        # review.py stores the observed content hash prefix at the end of the ID.
        version = item["id"].rsplit(":", 1)[-1]
        if re.fullmatch(r"[0-9a-f]{12}", version):
            return url, "change", version
    if url and item["type"] in {"window-source-error", "monitor-error"}:
        return url, "error", item.get("reason") or "unknown"
    # Never assume two unversioned changes describe the same page content.
    return url, "individual", item["id"]


def group_reviews(
    items: list[dict], applications: list[dict], today: date
) -> list[dict]:
    by_id = {item["id"]: _last_day(item) for item in applications}
    buckets = defaultdict(list)
    for item in items:
        if item["status"] in {"pending", "investigating"}:
            buckets[_group_key(item)].append(item)

    groups = []
    for (url, kind, version), members in buckets.items():
        ids = sorted({row["recordId"] for row in members if row.get("recordId")})
        dates = [by_id[key] for key in ids if key in by_id]
        active = [day for day in dates if day >= today]
        last = min(active, default=None)
        if last:
            priority = "urgent" if last <= today + timedelta(days=7) else "upcoming"
        elif (
            ids
            and len(dates) == len(ids)
            and all(row.get("recordId") for row in members)
        ):
            priority = "expired"
        else:
            priority = "unresolved"
        groups.append(
            {
                "priority": priority,
                "lastSubmissionDay": last.isoformat() if last else None,
                "kind": kind,
                "url": url,
                "contentHashPrefix": version if kind == "change" else None,
                "error": version if kind == "error" else None,
                "universityIds": sorted({row["universityId"] for row in members}),
                "recordIds": ids,
                "unexpiredRecords": len(active),
                "reviewIds": sorted(row["id"] for row in members),
                "investigating": sum(
                    row["status"] == "investigating" for row in members
                ),
                "firstDetectedAt": min(row["detectedAt"] for row in members),
            }
        )
    order = {"urgent": 0, "upcoming": 1, "unresolved": 2, "expired": 3}
    return sorted(
        groups,
        key=lambda g: (
            order[g["priority"]],
            g["lastSubmissionDay"] or "",
            -g["unexpiredRecords"],
            -len(g["recordIds"]),
            g["firstDetectedAt"],
            g["reviewIds"][0],
        ),
    )


def review_batches(groups: list[dict], applications: list[dict]) -> list[dict]:
    """Read a shared page once while keeping every version and decision separate."""
    schools = {r["id"]: r["universityId"] for r in applications}
    batches = []
    by_scope = {}
    for i, group in enumerate(groups):
        ids = group["recordIds"]
        uids = group["universityIds"]
        version = group["contentHashPrefix"]
        # Even one extra directory change or unknown window needs its own review.
        can_share = (
            group["kind"] == "change"
            and ids
            and len(uids) == 1
            and all(schools.get(key) == uids[0] for key in ids)
            and group["reviewIds"]
            == sorted(f"window-source-change:{key}:{version}" for key in ids)
        )
        key = (group["url"], tuple(uids), tuple(ids))
        batch = by_scope.get(key) if can_share else None
        if batch is None:
            batch = {
                "groupIndexes": [],
                "priority": group["priority"],
                "lastSubmissionDay": group["lastSubmissionDay"],
                "universityIds": uids,
                "reviewCount": 0,
                "investigating": 0,
            }
            batches.append(batch)
            if can_share:
                by_scope[key] = batch
        batch["groupIndexes"].append(i)
        batch["reviewCount"] += len(group["reviewIds"])
        batch["investigating"] += group["investigating"]
    return batches


def trust_followups(applications, schools, trust, reviews, today, *, replacements=None):
    """Track exclusions even when a source receipt expired without a new alert."""
    rows = []
    for record in applications:
        key = record["id"]
        status = trust.get(key, "current")
        if (
            status == "current"
            or key in (replacements or {})
            or record["universityId"] not in schools
            or _last_day(record) < today
        ):
            continue
        review = reviews.get(key)
        hold = review if review and review.action == "hold" else None
        failed = hold and getattr(hold, "replacement", None)
        rows.append(
            {
                "recordId": key,
                "universityId": record["universityId"],
                "status": status,
                "sourceUrl": record["sourceUrl"],
                "lastDay": _last_day(record).isoformat(),
                "recheckOn": (
                    hold.recheck_on if hold and not failed else today
                ).isoformat(),
                **({"replacementNeedsReview": True} if failed else {}),
                "reviewedHold": bool(hold),
            }
        )
    return sorted(rows, key=lambda r: (r["recheckOn"], r["lastDay"], r["recordId"]))


def trust_batches(rows, reviews):
    """One source visit for identical findings. Keep each course URL for review."""
    batches = {}
    for row in rows:
        key = row["recordId"]
        held = reviews.get(key) if row["reviewedHold"] else None
        reason = held.reason if held else row["status"]
        group = (
            row["universityId"],
            row["sourceUrl"],
            row["status"],
            row["recheckOn"],
            reason,
        )
        batch = batches.setdefault(
            group,
            {
                "universityId": row["universityId"],
                "sourceUrl": row["sourceUrl"],
                "reason": reason,
                "recheckOn": row["recheckOn"],
                "earliestLastSubmissionDay": row["lastDay"],
                "records": [],
            },
        )
        batch["earliestLastSubmissionDay"] = min(
            batch["earliestLastSubmissionDay"], row["lastDay"]
        )
        batch["records"].append(
            {
                "recordId": key,
                "reviewUrl": str(held.source_url) if held else row["sourceUrl"],
            }
        )
    return list(batches.values())


@dataclass
class PublishedDates:
    today: date
    universities: list[dict]
    schools: set[str]
    health: dict
    applications: list[dict]
    catalog_state: dict
    audit: dict
    deadlines: list[dict]
    monitors: dict

    def coverage_for(self, schools: set[str]) -> dict:
        return coverage(
            schools,
            self.health,
            self.applications,
            self.audit["recordTrustStatuses"],
            self.deadlines,
            self.today,
        )


def load_published_dates(today: date) -> PublishedDates:
    """Use the same trust checks for maintenance and renewal, keeping expired rows."""
    universities = read_json(UNIVERSITIES_PATH)["universities"]
    schools = {
        school["id"] for school in universities if not school.get("undergraduateOnly")
    }
    health = read_json(PROGRAMME_ADAPTER_HEALTH_PATH)["universities"]
    applications = read_json(APPLICATIONS_PATH)["applications"]
    catalog_state = read_json(PROGRAMME_CATALOG_STATE_PATH)["universities"]
    monitors = read_json(APPLICATION_SOURCE_STATE_PATH)["applications"]
    audit = audit_published_data(
        applications,
        catalog_state=catalog_state,
        adapter_health=health,
        source_state=monitors,
        today=today,
    )
    deadlines = deadline_only_records(
        load_reviewed_deadlines()["deadlines"],
        applications,
        trust_statuses=audit["recordTrustStatuses"],
    )
    return PublishedDates(
        today=today,
        universities=universities,
        schools=schools,
        health=health,
        applications=applications,
        catalog_state=catalog_state,
        audit=audit,
        deadlines=deadlines,
        monitors=monitors,
    )


def renewal_summary(report: dict) -> dict:
    """Include counts only. The source URLs and review details stay in the report."""
    if not report:
        return {}
    return {
        "asOf": date.fromisoformat(report["asOf"]).isoformat(),
        "scheduleChecks": {
            key: int(report["scheduleChecks"][key])
            for key in ("due", "renewed", "needsReview")
        },
        "deadlineFollowUps": {
            key: int(report["deadlineFollowUps"][key])
            for key in ("due", "checked", "deferred", "needsReview", "unavailable")
        },
    }


def _active_schedules(applications, today):
    proofs = load_checks()
    for row in applications:
        proof = proofs.get(row["id"])
        if (
            proof
            and _last_day(row) >= today
            and any(
                item.get("watchExcerpt") is True for item in proof.get("evidence", [])
            )
        ):
            yield row, proof


def snapshot(now: datetime, *, watch_fetcher=None, scan_openings=False) -> dict:
    today = now.date()
    published = load_published_dates(today)
    applications = published.applications
    qs_top_200 = {
        school["id"]
        for school in published.universities
        if school["id"] in published.schools
        and 1 <= (school.get("qsPosition") or 0) <= 200
    }
    queue = read_json(REVIEW_QUEUE_PATH)
    items = queue["items"]
    watches = queue.get("forecastWatches", [])
    groups = group_reviews(items, applications, today)
    corroborated = published.audit.get("corroboratedSources", {})
    reviews = window_reviews(applications)
    policies = read_json(GUIDANCE_PATH)
    rules = [CourseRule.model_validate(r) for r in policies.get("courseRules", [])]
    policy_checks = {}
    if rules:
        _, policy_checks = course_rules(
            rules,
            {s["id"]: s for s in published.universities},
            {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]},
            today,
        )
    due = [
        entry
        for entry in policies["policies"]
        if date.fromisoformat(entry["reviewThrough"]) <= today + timedelta(days=7)
    ]
    audit_rows = []
    legacy = catalogue_reviews()
    observed = review_queue(
        today=today, include_reviewed=True, evidence_audit=audit_rows
    )
    evidence_counts = defaultdict(Counter)
    for row in audit_rows:
        state = published.catalog_state.get(row["universityId"], {})
        # An old retained candidate can outlive its catalogue entry. It is
        # still useful to investigate but does not describe a current offer.
        if (
            row["status"] == "missing-evidence"
            and isinstance(state.get("programmes"), dict)
            and row["programmeId"] not in state["programmes"]
        ):
            row["status"] = "not-in-catalogue"
            if review := legacy.get(row["programmeId"]):
                row["catalogueDecision"] = review.kind
                row["recheckOn"] = review.recheck_on.isoformat()
        if row["status"] in {"general-calendar", "relative-year"}:
            check = policy_checks.get(row["programmeId"])
            if check and check["status"] == "current":
                row["policyDecision"] = check["decisions"][policy_scope(row)]
                row["reviewThrough"] = check["reviewThrough"]
        evidence_counts[row["universityId"]][row["status"]] += 1
    candidates = [row for row in observed if "reviewedId" not in row]
    batches = opening_groups(observed)
    checks_live, waiting = (
        check_watches(batches, today, watch_fetcher) if watch_fetcher else ([], [])
    )
    deferred = set(waiting)
    passages = (
        check_reviewed_passages(
            policies["policies"],
            published.deadlines,
            today,
            watch_fetcher,
            schedules=_active_schedules(applications, today),
        )
        if watch_fetcher
        else []
    )
    checks = {
        uid: data["adapterDiagnostics"]["sharedOpenings"]
        for uid, data in published.catalog_state.items()
        if "sharedOpenings" in data.get("adapterDiagnostics", {})
    }
    qs_stats = published.coverage_for(qs_top_200)
    changed_deadlines = [r for r in observed if "previousValues" in r]
    failed_deadlines = {r["reviewedId"] for r in changed_deadlines}
    failed_deadlines.update(
        p["deadlineId"]
        for p in passages
        if p["deadlineId"] and p["status"] != "matched"
    )
    trust = published.audit["recordTrustStatuses"]
    replacements = reviewed_replacements(
        applications,
        published.deadlines,
        trust,
        reviews,
        failed_deadlines,
        published.monitors,
    )
    followups = trust_followups(
        applications,
        published.schools,
        trust,
        reviews,
        today,
        replacements=replacements,
    )
    reopened = {r["recordId"] for r in followups if r.get("replacementNeedsReview")}
    qs_stats["outlook"] = coverage_outlook(qs_stats, today)
    qs_stats["fullWindowOutlook"] = coverage_outlook(qs_stats, today, full_windows=True)
    qs_stats["currentFullWindowTarget"] = qs_stats["fullWindowOutlook"][
        "currentTargetSchools"
    ]
    qs_stats["expiringSchoolSources"] = opening_sources(
        qs_stats, published.deadlines, today, expiring=True
    )
    qs_stats["deadlineOnlySchoolSources"] = opening_sources(
        qs_stats, published.deadlines, today, expiring=False
    )
    if scan_openings:
        pages = (
            qs_stats["expiringSchoolSources"] + qs_stats["deadlineOnlySchoolSources"]
        )
        qs_stats["openingScan"] = scan_pages(
            daily_pages(pages, today), published.deadlines, published.universities
        )
    return {
        "asOf": today.isoformat(),
        "renewal": renewal_summary(read_json(MASTERS_RENEWAL_PATH, {})),
        "deadlineEvidence": {
            "byUniversity": dict(evidence_counts),
            "observations": audit_rows,
        },
        "guidanceDue": due,
        "passageChecks": passages,
        "catalogueReviewsDue": [
            r.model_dump(by_alias=True, mode="json", exclude_none=True)
            for r in legacy.values()
            if r.recheck_on <= today + timedelta(days=7)
        ],
        "courseRulesDue": [
            {"programmeId": pid, **check}
            for pid, check in policy_checks.items()
            if check["status"] != "not-yet-reviewed"
            and (
                check["status"] != "current"
                or date.fromisoformat(check["reviewThrough"])
                <= today + timedelta(days=7)
            )
        ],
        "openingGroups": batches,
        "noticeSearches": notice_searches(
            [g for g in batches if g["scope"]["membershipHash"] not in deferred]
        ),
        "openingWatches": checks_live,
        "waitingForOpening": waiting,
        "openingChecks": checks,
        "deadlineChanges": changed_deadlines,
        "deadlineReview": [r for r in candidates if not r.get("reviewBlocker")],
        "blockedIntakes": [r for r in candidates if r.get("reviewBlocker")],
        "windowReviewsDue": [
            r.model_dump(mode="json", by_alias=True)
            for r in reviews.values()
            if r.record_id not in replacements
            and (r.recheck_on <= today or r.record_id in reopened)
        ],
        "fullRefresh": full_refresh_status(read_json(REFRESH_STATUS_PATH, {}), now),
        "coverage": published.coverage_for(published.schools),
        "qsTop200Coverage": qs_stats,
        "reviewItems": sum(len(group["reviewIds"]) for group in groups),
        "reviewWorkload": workload(items, watches, today),
        "corroboratedSources": corroborated,
        "reviewedReplacements": replacements,
        "trustFollowUps": followups,
        "trustReviewBatches": trust_batches(followups, reviews),
        "sourceChecksDue": [
            key
            for key, proof in corroborated.items()
            if date.fromisoformat(proof["expiresOn"]) <= today + timedelta(days=7)
        ],
        "followUps": {r["id"]: r["followUp"] for r in items if r.get("followUp")},
        "forecastWatches": watches,
        "reviewGroups": groups,
        "reviewBatches": review_batches(groups, applications),
    }


def render_summary(report: dict) -> str:
    refresh = report["fullRefresh"]
    stats = report["coverage"]
    groups = report["reviewGroups"]
    urgent = [group for group in groups if group["priority"] == "urgent"]
    lines = [
        f"### Master's maintenance · {report['asOf']} UTC",
        "",
        f"Checked-in full refresh **{refresh['status']}** · {refresh['lastRun'] or 'unknown'}",
        "",
        "| Metric | Schools | Records |",
        "| --- | ---: | ---: |",
        f"| Master's directory | {stats['schools']} | — |",
        f"| Healthy adapters | {stats['healthyAdapters']} | — |",
        f"| Healthy, no unexpired trusted full window | {len(stats['healthyWithoutCurrentWindows'])} | — |",
        f"| Unexpired trusted official windows | {stats['schoolsWithUsableWindows']} | {stats['usableWindows']} |",
        f"| Open official windows | {stats['schoolsWithOpenWindows']} | {stats['openWindows']} |",
        f"| Unexpired reviewed deadlines only | {stats['schoolsWithReviewedDeadlines']} | {stats['reviewedDeadlines']} |",
        f"| Schools with either kind of date | {stats['schoolsWithAnyDate']} | — |",
        f"| Excluded by trust checks, still unexpired | — | {sum(stats['excludedWindows'].values())} |",
        "",
        "Estimates and recurring dates are excluded. A deadline alone does not imply open status.",
        "",
        f"**{report['reviewItems']} review items** grouped into **{len(groups)} tasks**, "
        f"including **{len(urgent)}** with applications closing within seven days. See maintenance.json for the full queue.",
    ]
    if qs := report.get("qsTop200Coverage"):
        lines.extend(
            [
                "",
                f"QS top 200 · **{qs['schoolsWithAnyDate']}/{qs['schools']}** schools with official dates "
                f"· {qs['schoolsWithWindowsOnly']} windows only "
                f"· {qs['schoolsWithDeadlinesOnly']} deadlines only "
                f"· {qs['schoolsWithBoth']} both · {len(qs['schoolsWithoutDates'])} neither.",
                f"Schools with a last submission day within 30 days · **{len(qs['expiringWithin30Days'])}**. "
                "See qsTop200Coverage.expiringWithin30Days in maintenance.json.",
                "",
            ]
        )
        if outlook := qs.get("outlook"):
            lines.append(
                f"With no changes except deadlines expiring through {outlook['through']}, "
                f"**{outlook['schoolsAfter30Days']}/{qs['schools']}** schools retain dates "
                f"({OFFICIAL_DATE_TARGET_PERCENT}% target: {outlook['targetSchools']})."
            )
            if first := outlook["firstDayBelowTarget"]:
                lines.append(
                    f"**Below target from {first}.** Additional schools needed by the end "
                    f"of the period · **{outlook['additionalSchoolsNeeded']}**. "
                    "Check the earliest losses first."
                )
            lines.append("")
        if full := qs.get("fullWindowOutlook"):
            if "currentFullWindowTarget" in qs:
                lines.append(
                    f"Current full periods · **{qs['schoolsWithUsableWindows']}/{qs['schools']}** "
                    f"({CURRENT_WINDOW_TARGET_PERCENT}% target of {qs['currentFullWindowTarget']} schools). "
                    f"Review {len(qs['expiringSchoolSources'])} pages for expiring schools "
                    "in qsTop200Coverage.expiringSchoolSources."
                )
                if gap := full.get("additionalSchoolsNeededNow"):
                    lines.append(
                        f"**{gap}** more schools need a full period today. "
                        f"Prioritise at least **{full['minimumDurableAdditions']}** "
                        f"uncovered schools with periods valid through {full['through']} "
                        "to meet both targets."
                    )
                elif first := full.get("firstDayBelowCurrentTarget"):
                    lines.append(
                        f"With expiry alone the first day below {CURRENT_WINDOW_TARGET_PERCENT}% "
                        f"full coverage is **{first}**."
                    )
            lines.append(
                f"With expiry alone, **{full['schoolsAfter30Days']}/{qs['schools']}** "
                f"schools retain full application periods on {full['through']} "
                f"({FULL_WINDOW_TARGET_PERCENT}% target of {full['targetSchools']} schools). "
                "See qsTop200Coverage.fullWindowsExpiringWithin30Days."
            )
            if first := full["firstDayBelowTarget"]:
                lines.append(
                    f"**Full periods below target from {first}.** "
                    f"Additional schools needed by {full['through']} · "
                    f"**{full['additionalSchoolsNeeded']}**."
                )
            lines.append(
                f"**{len(qs['openingReviewPriorities'])} schools** lack a complete "
                "period at that horizon but retain a reviewed deadline. "
                "See qsTop200Coverage.openingReviewPriorities."
            )
            if "deadlineOnlySchoolSources" in qs:
                lines.append(
                    f"Schools without a current period have **{len(qs['deadlineOnlySchoolSources'])}** "
                    "source pages in qsTop200Coverage.deadlineOnlySchoolSources."
                )
            if "openingScan" in qs:
                scanned = Counter(row["status"] for row in qs["openingScan"])
                lines.append(
                    f"Opening date scan · {scanned.total()} pages, **{scanned['review']}** "
                    f"with possible openings, {scanned['check-deadline']} missing a matching deadline, "
                    f"{scanned['unavailable'] + scanned['untrusted'] + scanned['non-html']} "
                    "unavailable or unsupported. Check the intake, route and round in "
                    "qsTop200Coverage.openingScan before proposing any change."
                )
            lines.append("")
    # Keep untrusted scraped URLs and error text out of the Markdown summary.
    if renewal := report.get("renewal"):
        checks = renewal["scheduleChecks"]
        pages = renewal["deadlineFollowUps"]
        lines.extend(
            [
                f"Last renewal run · {renewal['asOf']} UTC. Reviewed schedules · "
                f"{checks['due']} due, **{checks['renewed']} renewed**, "
                f"**{checks['needsReview']} awaiting review**.",
                f"Deadline-only sources · {pages['checked']} checked, "
                f"{pages['deferred']} deferred, {pages['unavailable']} unavailable, "
                f"**{pages['needsReview']} awaiting review**.",
                "See `data/ops/reports/masters-renewal.json` for the source checks and reasons.",
                "",
            ]
        )
    if "reviewWorkload" in report:
        counts = report["reviewWorkload"]
        if "trustFollowUps" in report:
            pending = report["trustFollowUps"]
            due = sum(row["recheckOn"] <= report["asOf"] for row in pending)
            lines.append(
                f"Unexpired exclusions requiring follow-up **{len(pending)}**, due **{due}**. "
                f"See trustFollowUps and trustReviewBatches ({len(report.get('trustReviewBatches', []))} groups). "
                f"Reviewed replacements **{len(report.get('reviewedReplacements', {}))}**. "
                "Original records remain excluded."
            )
        lines.append(
            f"Independently verified dates **{len(report.get('corroboratedSources', {}))}**. "
            f"Evidence expiring in the next week **{len(report.get('sourceChecksDue', []))}**."
        )
        lines.append(
            f"Unassigned **{counts['unassigned']}**, scheduled **{counts['scheduled']}** "
            f"(due **{counts['due']}**). Estimate source watches **{counts['forecastSources']}** "
            f"(due **{counts['forecastRechecksDue']}**)."
        )
    if "reviewBatches" in report:
        work = report["reviewBatches"]
        lines.append(
            f"Use reviewBatches for **{len(work)} source checks** in priority order. "
            f"{len(groups) - len(work)} repeat visits share the same page and windows. "
            "Review each version separately."
        )
    if "openingGroups" in report:
        batches = report["openingGroups"]
        checks = list(report["openingChecks"].values())
        lines += [
            "",
            "#### Opening dates to verify",
            "",
            f"{sum(g['scope']['count'] for g in batches)} observations across "
            f"{len(batches)} source and route groups, including previously reviewed deadlines.",
            f"{len(report['deadlineChanges'])} observed changes to reviewed deadlines. "
            f"{sum(c['applied'] for c in checks)} windows matched reviewed opening notices. "
            f"{sum(len(c['reviewRequired']) for c in checks)} groups require rechecking.",
            f"{len(report['noticeSearches'])} notice searches by school, intake and applicant category. "
            "Verify each underlying programme group separately. Changed records and follow-ups are separate.",
            "See noticeSearches, openingGroups, openingChecks and deadlineChanges in maintenance.json.",
        ]
        watches = report.get("openingWatches", [])
        if watches:
            lines.append(
                f"{len(report['waitingForOpening'])} reviewed groups awaiting new guidance. "
                f"{sum(bool(w['reasons']) for w in watches)} watches require attention. "
                "See openingWatches and waitingForOpening in maintenance.json."
            )
        for watch in watches:
            if delta := watch.get("scopeChanges"):
                lines.append(
                    f"- {watch['universityId']} · {watch['intake']} · "
                    f"{len(delta['newOrChanged'])} new or changed groups · "
                    f"{len(delta['noLongerMatched'])} prior groups no longer matched. "
                    "See openingWatches.scopeChanges for programme IDs."
                )
        for item in report["noticeSearches"][:8]:
            school = re.sub(r"[^a-zA-Z0-9-]", "", item["universityId"])[:90]
            intake = re.sub(r"[^a-zA-Z0-9 /-]", "", item["intake"])[:48]
            categories = re.sub(
                r"[^a-zA-Z0-9, -]", "", ", ".join(item["applicantCategories"])
            )[:110]
            lines.append(
                f"- {school} · {intake} · {categories} · {item['programmes']} programmes · "
                f"first deadline {item['firstDeadline']}"
            )
    if "deadlineEvidence" in report:
        counts = report["deadlineEvidence"]["byUniversity"]
        observations = report["deadlineEvidence"]["observations"]
        linked = sum("reviewedId" in r for r in observations)
        waiting = [r["followUp"] for r in observations if "followUp" in r]
        decisions = Counter(
            r["policyDecision"] for r in observations if "policyDecision" in r
        )
        unreviewed = sum(
            r["status"] in {"general-calendar", "relative-year"}
            and "policyDecision" not in r
            for r in observations
        )
        lines.extend(
            [
                "",
                "#### Deadline evidence by university",
                "",
                "Window-level evidence and older observations missing full-text proof. "
                "These are observations before review and deduplication. See deadlineEvidence in maintenance.json.",
                f"{linked} limited catalogue rows matched separately reviewed dates. "
                f"Evidence follow-ups pending {len(waiting)}, due {sum(w['due'] for w in waiting)}.",
                f"Course policies cover {decisions.total()} observations, including "
                f"{decisions['guidance']} standard rules, {decisions['exception']} exceptions "
                f"and {decisions['check-source']} on hold. {unreviewed} unreviewed. "
                f"{len(report.get('courseRulesDue', []))} programmes to recheck in courseRulesDue.",
            ]
        )
        for uid, values in sorted(counts.items()):
            school = re.sub(r"[^a-zA-Z0-9-]", "", uid)[:90]
            summary = ", ".join(
                f"{re.sub('[^a-zA-Z0-9-]', '', key)[:50]} {n}"
                for key, n in sorted(values.items())
            )
            lines.append(f"- {school} · {summary}")
    if "deadlineReview" in report:
        drafts = report["deadlineReview"]
        follow_ups = [
            item["followUp"]
            for item in drafts + report.get("blockedIntakes", [])
            if "followUp" in item
        ]
        programmes = {item["draft"]["programmeId"] for item in drafts}
        lines += [
            "",
            f"Deadline-only review queue · {len(drafts)} observations for "
            f"{len(programmes)} programmes pending verification.",
            f"Intake year or month requires correction · {len(report.get('blockedIntakes', []))} observations.",
            f"Recorded follow-ups across both lists · {len(follow_ups)}, "
            f"{sum(note['due'] for note in follow_ups)} due for another check.",
            f"Guidance expiring within a week or expired · {len(report['guidanceDue'])} policies.",
            "See deadlineReview, blockedIntakes and guidanceDue in maintenance.json. "
            "These lists do not authorize automatic publication.",
        ]
    if urgent:
        lines += ["", "#### Most urgent groups", ""]
        checks_due = [(task, 1) for task in urgent]
        if "reviewBatches" in report:
            checks_due = [
                (groups[b["groupIndexes"][0]], len(b["groupIndexes"]))
                for b in report["reviewBatches"]
                if b["priority"] == "urgent"
            ]
        for task, versions in checks_due[:10]:
            school = re.sub(r"[^a-zA-Z0-9-]", "", task["universityIds"][0])[:90]
            version = task["contentHashPrefix"] or task["kind"]
            if versions > 1:
                version = f"{versions} versions"
            lines.append(
                f"- {task['lastSubmissionDay']} · {school} · {version} · "
                f"{task['unexpiredRecords']} unexpired windows"
            )
    if passages := report.get("passageChecks"):
        pages = {p["sourceUrl"] for p in passages}
        affected = {p["programmeId"] for p in passages if p["status"] != "matched"}
        lines.append(
            f"Checked {len(passages)} reviewed passages on {len(pages)} pages. "
            f"{len(affected)} programmes need review. See passageChecks in maintenance.json."
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check-notices", action="store_true")
    args = parser.parse_args()
    output = args.output
    fetcher = None
    if args.check_notices:
        from .programme_discovery import fetch_catalog

        fetcher = fetch_catalog
    report = snapshot(
        datetime.now(timezone.utc),
        watch_fetcher=fetcher,
        scan_openings=args.check_notices,
    )
    for pid in sorted(
        {p["programmeId"] for p in report["passageChecks"] if p["status"] != "matched"}
    ):
        label = re.sub(r"[^a-zA-Z0-9-]", "", pid)[:110]
        print(
            f"::warning title=Recheck official admissions evidence::{label} has changed or unavailable evidence. See passageChecks."
        )
    for watch in report["openingWatches"]:
        if watch["reasons"]:
            school = re.sub(r"[^a-zA-Z0-9-]", "", watch["universityId"])[:90]
            print(
                f"::warning title=Review master's opening guidance::{school} "
                f"({', '.join(watch['reasons'])}). See maintenance.json."
            )
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "maintenance.json", report)
    (output / "summary.md").write_text(render_summary(report), encoding="utf-8")
    if report["fullRefresh"]["status"] != "current":
        print(
            "::warning title=Master's full refresh overdue::"
            "Last successful full refresh is missing, invalid or older than 48 hours. "
            "Check the last scheduled run and its publication tests."
        )


if __name__ == "__main__":
    main()
