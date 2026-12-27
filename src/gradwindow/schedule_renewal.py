"""Renew a reviewed calendar check only from a complete, unchanged daily fetch."""

from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta

from .deadline_followups import _CYCLE
from .evidence_store import read_evidence_snapshot
from .intakes import parse_intake_details
from .io import read_json, write_json
from .monitor import FINGERPRINT_VERSION
from .paths import (
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    EVIDENCE_DIR,
    PROGRAMME_ADAPTER_HEALTH_PATH,
    PROGRAMME_CANDIDATES_PATH,
    PROGRAMME_CATALOG_STATE_PATH,
    REVIEW_QUEUE_PATH,
    WINDOW_CANDIDATES_PATH,
)
from .published_data_audit import audit_published_data
from .schedule_dates import schedule_dates_match
from .verified_sources import MAX_AGE, PATH, _bound, _day, _instant, load_checks
from .window_reviews import observation_fingerprint

RECHECK_AFTER = timedelta(days=21)


def _active(row, today):
    day = date.fromisoformat(row["closesAt"])
    return day > today or (day == today and row.get("deadlineSemantics") != "before")


def schedule_watches(applications, previous, checks, today):
    """Reserve normal retry slots while the original verification is still valid."""
    watches = {}
    for row in applications:
        proof = checks.get(row["id"])
        if (
            not proof
            or proof["method"] != "reviewed-schedule"
            or not _active(row, today)
            or not _bound(row, proof, today)
        ):
            continue
        due = _day(proof["checkedAt"]) + RECHECK_AFTER
        url = row["sourceUrl"]
        last = _day((previous.get(url) or {}).get("checkedAt"))
        if due <= today and (not last or last < today):
            watches[url] = min(watches.get(url, due), due)
    return [{"url": url, "recheckOn": due.isoformat()} for url, due in watches.items()]


def reviewed_range(row, proof, monitor, text):
    """Allow special formats only on a current, fingerprint-bound schedule."""
    today = _day(monitor.get("checkedAt"))
    if (
        not proof
        or proof.get("method") != "reviewed-schedule"
        or not today
        or not _active(row, today)
        or not _bound(row, proof, today)
        or not proof.get("monitorHash")
        or proof["monitorHash"] != monitor.get("contentHash")
        or monitor.get("pendingContentHash")
        or monitor.get("changeDetected")
        or monitor.get("changed")
        or monitor.get("url") != row["sourceUrl"]
        or monitor.get("truncated") is not False
        or monitor.get("httpStatus") != 200
    ):
        return False
    dates = [row["opensAt"], row["closesAt"]]
    evidence = proof.get("evidence", [])
    return (
        all(v["sourceUrl"] == row["sourceUrl"] for v in evidence)
        and any(schedule_dates_match(v["excerpt"], dates) for v in evidence)
        and schedule_dates_match(text, dates)
    )


def _decisions(today):
    approved, pending = set(), set()
    for path in (WINDOW_CANDIDATES_PATH, PROGRAMME_CANDIDATES_PATH, REVIEW_QUEUE_PATH):
        for item in read_json(path)["items"]:
            row = item.get("record", {})
            if item.get("status") == "pending":
                pending.update(
                    (
                        row.get("id"),
                        row.get("scopeId"),
                        item.get("recordId"),
                        item.get("programmeId"),
                        item.get("programme", {}).get("id"),
                        item.get("url"),
                        item.get("sourceUrl"),
                        row.get("sourceUrl"),
                    )
                )
            elif (
                path == WINDOW_CANDIDATES_PATH
                and item.get("status") == "approved"
                and item.get("openingBasis") == "official"
                and item.get("reviewedBy", "").strip()
                and (reviewed := _day(item.get("reviewedAt")))
                and reviewed <= today
                and item.get("sourceUrl") == row.get("sourceUrl")
                and item.get("universityId") == row.get("universityId")
            ):
                approved.add(observation_fingerprint(row))
    return approved, pending


def _check_record(row, proof, monitor, today):
    # The audit independently checks the exact source URL, record fingerprint,
    # scoped catalogue gap, monitor hash, HTTP status and conflicting evidence.
    checked = monitor.get("checkedAt")
    if (
        monitor.get("runStatus") != "checked"
        or _day(checked) != today
        or monitor.get("lastSuccessfulAt") != checked
        or monitor.get("truncated") is not False
        or monitor.get("pendingChangeCount")
        or monitor.get("fingerprintVersion") != FINGERPRINT_VERSION
        or not re.fullmatch("[0-9a-f]{64}", proof.get("monitorHash", ""))
    ):
        return "incomplete-check"

    dates = [row["opensAt"], row["closesAt"]]
    if not any(schedule_dates_match(v["excerpt"], dates) for v in proof["evidence"]):
        return "missing-reviewed-dates"
    # The monitor deliberately keeps the old snapshot when dates disappear.
    # Only the snapshot from this exact run can confirm the original dates.
    snapshot = (
        read_evidence_snapshot(EVIDENCE_DIR, row["universityId"], row["id"]) or {}
    )
    excerpt = snapshot.get("excerpt", "")
    if (
        snapshot.get("recordId") != row["id"]
        or snapshot.get("universityId") != row["universityId"]
        or snapshot.get("sourceUrl") != row["sourceUrl"]
        or snapshot.get("finalUrl") != row["sourceUrl"]
        or snapshot.get("capturedAt") != checked
        or snapshot.get("contentHash") != proof["monitorHash"]
        or snapshot.get("truncated") is not False
        or snapshot.get("excerptHash") != hashlib.sha256(excerpt.encode()).hexdigest()
        or not schedule_dates_match(excerpt, dates)
    ):
        return "missing-current-dates"
    year = parse_intake_details(row["intake"])["cycleYear"]
    context = " ".join(
        [
            snapshot.get("matchedTextBefore", ""),
            excerpt,
            snapshot.get("matchedTextAfter", ""),
        ]
    )
    if any(int(m[1] or m[2]) > year for m in _CYCLE.finditer(context)):
        return "new-cycle"
    return None


def _review_reason(proof, ids, monitors, previous):
    # A page reverting to its old content cannot clear an observed change.
    # A new explicit review issues a new proof timestamp.
    stamp = proof["checkedAt"]
    for key in ids:
        if (key, stamp) in previous:
            return previous[key, stamp]
        monitor = monitors.get(key, {})
        checked = _instant(monitor.get("checkedAt"))
        if (
            checked
            and checked > _instant(stamp)
            and (
                monitor.get("changed")
                or monitor.get("changeDetected")
                or monitor.get("pendingContentHash")
                or (
                    monitor.get("status") == "ok"
                    and monitor.get("contentHash")
                    and monitor["contentHash"] != proof.get("monitorHash")
                )
            )
        ):
            return "page-changed"
    return None


def run_schedule_checks(today: date, previous: dict | None = None) -> dict:
    """Only update the check timestamp. Never approve or modify an application."""
    checks = load_checks(PATH)
    payload = read_json(PATH)
    records = {r["id"]: r for r in read_json(APPLICATIONS_PATH)["applications"]}
    monitors = read_json(APPLICATION_SOURCE_STATE_PATH)["applications"]
    pending_changes = {
        (key, detail["checkedAt"]): detail["reason"]
        for detail in (previous or {}).get("details", [])
        if detail.get("status") == "needs-review"
        and detail.get("reason") in {"page-changed", "new-cycle"}
        for key in detail["recordIds"]
    }
    due = []
    for proof in payload["checks"]:
        if proof["method"] != "reviewed-schedule":
            continue
        ids = [
            k
            for k in proof["observations"]
            if k not in records or _active(records[k], today)
        ]
        if ids and (
            _day(proof["checkedAt"]) + RECHECK_AFTER <= today
            or _review_reason(proof, ids, monitors, pending_changes)
        ):
            due.append((proof, ids))
    if not due:
        return {"due": 0, "renewed": 0, "needsReview": 0, "details": []}

    approved, pending = _decisions(today)
    audit = audit_published_data(
        [records[k] for _, ids in due for k in ids if k in records],
        catalog_state=read_json(PROGRAMME_CATALOG_STATE_PATH)["universities"],
        adapter_health=read_json(PROGRAMME_ADAPTER_HEALTH_PATH)["universities"],
        source_state=monitors,
        source_checks=checks,
        today=today,
    )

    def blocker(proof, ids):
        stamp = _instant(proof["checkedAt"])
        reviewed = _instant(proof.get("reviewedAt", proof["checkedAt"]))
        if not reviewed or reviewed > stamp or stamp.date() + MAX_AGE <= today:
            return "verification-expired"
        if not proof.get("evidence"):
            return "missing-reviewed-dates"
        if any(v["sourceUrl"] != proof["sourceUrl"] for v in proof["evidence"]):
            return "multiple-sources"
        if pending.intersection([*ids, proof["sourceUrl"], proof["programmeId"]]):
            return "pending-review"
        for key in ids:
            row = records.get(key)
            if not row or observation_fingerprint(row) not in approved:
                return "missing-approval"
            verified = audit["corroboratedSources"].get(key, {})
            if verified.get("method") != "reviewed-schedule" or checks[key] != proof:
                return "unconfirmed-schedule"
            if reason := _check_record(row, proof, monitors[key], today):
                return reason
        if len({monitors[k]["checkedAt"] for k in ids}) != 1:
            return "mixed-checks"
        return None

    details = []
    renewed = 0
    for proof, ids in due:
        reason = _review_reason(proof, ids, monitors, pending_changes) or blocker(
            proof, ids
        )
        if not reason:
            proof.setdefault("reviewedAt", proof["checkedAt"])
            proof["checkedAt"] = monitors[ids[0]]["checkedAt"]
            renewed += 1
        details.append(
            {
                "universityId": proof["universityId"],
                "programmeId": proof["programmeId"],
                "sourceUrl": proof["sourceUrl"],
                "recordIds": ids,
                "status": "needs-review" if reason else "renewed",
                "reason": reason or "unchanged",
                "checkedAt": proof["checkedAt"],
            }
        )
    if renewed:
        write_json(PATH, payload)
    return {
        "due": len(due),
        "renewed": renewed,
        "needsReview": len(due) - renewed,
        "details": details,
    }
