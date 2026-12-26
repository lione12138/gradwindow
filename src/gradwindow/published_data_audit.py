from __future__ import annotations

from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from .io import read_json, write_json
from .paths import (
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    PROGRAMME_ADAPTER_HEALTH_PATH,
    PROGRAMME_CATALOG_STATE_PATH,
    PUBLISHED_DATA_AUDIT_PATH,
    PUBLISHED_DATA_AUDIT_REPORT_PATH,
)
from .verified_sources import corroboration, load_checks
from .window_reviews import window_reviews

DEADLINE_AFTER_INTAKE_TOLERANCE = timedelta(days=45)
FLEXIBLE_ENTRY_MARKERS = (
    "flexible entry",
    "multiple start dates",
    "multiple dates",
    "rolling admission",
    "rolling application",
)
HIGH_RISK_RECONCILED_FIELDS = ("opensAt", "closesAt")
LOW_RISK_RECONCILED_FIELDS = ("sourceUrl",)
RECONCILED_FIELDS = HIGH_RISK_RECONCILED_FIELDS + LOW_RISK_RECONCILED_FIELDS
FLEXIBLE_ENTRY_PATTERNS = {"multiple-starts", "rolling", "flexible"}
UNAVAILABLE_SOURCE_STATUSES = {"blocked", "error", "http-error"}
TRUST_STATUS_PRIORITY = {
    "current": 0,
    "source-unavailable": 1,
    "stale": 2,
    "needs-review": 3,
}


def snapshot_covers_programme(state: dict, programme_id: str) -> bool:
    """A bounded/failed detail fetch cannot establish that dates disappeared."""
    diagnostics = state.get("adapterDiagnostics") or {}
    return (
        diagnostics.get("catalogueComplete") is not False
        and programme_id not in diagnostics.get("detailUnvisitedProgrammeIds", [])
        and programme_id not in diagnostics.get("detailFailedProgrammeIds", [])
    )


def audit_published_data(
    applications: list[dict],
    *,
    catalog_state: dict[str, dict] | None = None,
    adapter_health: dict[str, dict] | None = None,
    source_state: dict[str, dict] | None = None,
    source_checks: dict[str, dict] | None = None,
    today: date | None = None,
) -> dict:
    today = today or date.today()
    catalog_state = catalog_state or {}
    adapter_health = adapter_health or {}
    source_state = source_state or {}
    issues = []
    trust_statuses = {item["id"]: "current" for item in applications}
    reviews = window_reviews(applications)
    if source_checks is None:
        source_checks = load_checks()
    verified = {}
    for item in applications:
        if source_state.get(item["id"], {}).get("status") in (
            UNAVAILABLE_SOURCE_STATUSES
        ):
            proof = corroboration(
                item,
                catalog_state.get(item["universityId"], {}),
                source_state[item["id"]],
                source_checks.get(item["id"]),
                today,
            )
            if proof:
                verified[item["id"]] = proof
            else:
                trust_statuses[item["id"]] = "source-unavailable"

    for item in applications:
        review = reviews.get(item["id"])
        if review and review.action == "hold":
            _set_trust_status(trust_statuses, item["id"], "needs-review")
            issues.append(
                {
                    "type": "reviewed-window-hold",
                    "severity": "high",
                    "universityId": review.university_id,
                    "recordId": item["id"],
                    "intake": item["intake"],
                    "closesAt": item["closesAt"],
                    "sourceUrl": str(review.source_url),
                    "recommendedAction": "verify-intake-and-opening",
                    "seoDisposition": "quarantine",
                    "recheckOn": review.recheck_on.isoformat(),
                }
            )
            continue
        if issue := _suspicious_intake_issue(item):
            issues.append(issue)
            _set_trust_status(trust_statuses, item["id"], "needs-review")

    for item in applications:
        university_id = item.get("universityId")
        health = adapter_health.get(university_id, {})
        state = catalog_state.get(university_id, {})
        # A failed notice check can itself trigger a school-level count drop.
        # Keep affected records out of the trusted set even during maintenance.
        checks = (state.get("adapterDiagnostics") or {}).get("sharedOpenings", {})
        if (
            item.get("scopeType") == "programme"
            and item["closesAt"] >= today.isoformat()
            and any(
                failure.get("affectedScope")
                and failure["sourceUrl"] in item.get("evidence", "")
                and all(item.get(k) == v for k, v in failure["affectedScope"].items())
                for failure in checks.get("reviewRequired", [])
            )
        ):
            issues.append(
                {
                    "type": "shared-opening-needs-review",
                    "severity": "high",
                    "universityId": university_id,
                    "recordId": item["id"],
                    "intake": item["intake"],
                    "closesAt": item["closesAt"],
                    "sourceUrl": item["sourceUrl"],
                    "seoDisposition": "quarantine",
                    "recommendedAction": "review-opening-notice",
                }
            )
            _set_trust_status(trust_statuses, item["id"], "needs-review")
            continue
        if (
            item.get("scopeType") != "programme"
            or health.get("healthStatus") != "ok"
            or not isinstance(state.get("windows"), dict)
            or not snapshot_covers_programme(state, item.get("scopeId", ""))
            or date.fromisoformat(item["closesAt"]) < today
        ):
            continue
        # A catalogue captured before a subsequent official review cannot
        # invalidate that review. Same-day checks remain eligible because
        # verifiedAt has day precision and cannot establish ordering.
        snapshot_at = state.get("lastSuccessfulAt") or state.get("checkedAt")
        verified_at = item.get("verifiedAt")
        if snapshot_at and verified_at:
            try:
                snapshot_day = date.fromisoformat(str(snapshot_at)[:10])
                verified_day = date.fromisoformat(str(verified_at)[:10])
            except ValueError:
                pass
            else:
                if snapshot_day < verified_day <= today:
                    continue
        snapshot = state["windows"]
        identity = _published_window_identity(item)
        current = snapshot.get(identity)
        if current is None:
            if proof := corroboration(
                item,
                state,
                source_state.get(item["id"], {}),
                source_checks.get(item["id"]),
                today,
                missing=True,
            ):
                verified[item["id"]] = proof
                continue
            # A deadline-only catalogue with differently named rounds cannot
            # refute a reviewed full window corroborated by that same deadline.
            # Keep applicant categories scoped; a different audience is not proof.
            partial_matches = [
                value
                for key, value in snapshot.items()
                if value.get("programmeId") == item.get("scopeId")
                and value.get("intake") == item.get("intake")
                and key.rsplit("::", 1)[-1] == identity.rsplit("::", 1)[-1]
            ]
            if partial_matches and all(
                not value.get("opensAt")
                and value.get("closesAt") == item.get("closesAt")
                for value in partial_matches
            ):
                continue
            issues.append(
                {
                    "type": "published-record-missing-from-snapshot",
                    "universityId": university_id,
                    "recordId": item["id"],
                    "intake": item["intake"],
                    "closesAt": item["closesAt"],
                    "sourceUrl": item["sourceUrl"],
                    "snapshotIdentity": identity,
                    "lastSuccessfulAdapterCheck": health.get("lastSuccessfulAt")
                    or state.get("lastSuccessfulAt")
                    or state.get("checkedAt"),
                    "recommendedAction": "retire-or-correct-review",
                    "seoDisposition": "quarantine",
                }
            )
            _set_trust_status(trust_statuses, item["id"], "stale")
            continue
        differences = {
            field: {"published": item.get(field), "snapshot": current.get(field)}
            for field in RECONCILED_FIELDS
            if item.get(field) != current.get(field)
        }
        if differences:
            high_risk_differences = {
                field: difference
                for field, difference in differences.items()
                if field in HIGH_RISK_RECONCILED_FIELDS
            }
            if not high_risk_differences:
                issues.append(
                    {
                        "type": "published-record-source-url-changed",
                        "severity": "low",
                        "universityId": university_id,
                        "recordId": item["id"],
                        "intake": item["intake"],
                        "closesAt": item["closesAt"],
                        "sourceUrl": item["sourceUrl"],
                        "snapshotIdentity": identity,
                        "differences": differences,
                        "lastSuccessfulAdapterCheck": health.get("lastSuccessfulAt")
                        or state.get("lastSuccessfulAt")
                        or state.get("checkedAt"),
                        "recommendedAction": "canonicalise-source-url-review",
                        "seoDisposition": "allow",
                    }
                )
                continue
            issues.append(
                {
                    "type": "published-record-changed-from-snapshot",
                    "severity": "high",
                    "universityId": university_id,
                    "recordId": item["id"],
                    "intake": item["intake"],
                    "closesAt": item["closesAt"],
                    "sourceUrl": item["sourceUrl"],
                    "snapshotIdentity": identity,
                    "differences": differences,
                    "lastSuccessfulAdapterCheck": health.get("lastSuccessfulAt")
                    or state.get("lastSuccessfulAt")
                    or state.get("checkedAt"),
                    "recommendedAction": "correct-published-record-review",
                    "seoDisposition": "quarantine",
                }
            )
            _set_trust_status(trust_statuses, item["id"], "needs-review")

    issues.sort(
        key=lambda item: (
            item["universityId"],
            item["recordId"],
            item["type"],
        )
    )
    issue_counts = Counter(item["type"] for item in issues)
    quarantined_ids = sorted(
        {item["recordId"] for item in issues if item["seoDisposition"] == "quarantine"}
    )
    return {
        "generatedFor": today.isoformat(),
        "summary": {
            "issues": len(issues),
            "universitiesNeedingReview": len({item["universityId"] for item in issues}),
            "quarantinedRecords": len(quarantined_ids),
            "suspiciousIntakeWindows": issue_counts["suspicious-intake-window"],
            "publishedRecordsMissingFromSnapshot": issue_counts[
                "published-record-missing-from-snapshot"
            ],
            "publishedRecordsChangedFromSnapshot": issue_counts[
                "published-record-changed-from-snapshot"
            ],
            "publishedRecordSourceUrlChanges": issue_counts[
                "published-record-source-url-changed"
            ],
        },
        "quarantinedRecordIds": quarantined_ids,
        "recordTrustStatuses": dict(sorted(trust_statuses.items())),
        "corroboratedSources": {
            key: verified[key]
            for key in sorted(verified)
            if trust_statuses[key] == "current"
        },
        "issues": issues,
    }


def generate_published_data_audit(
    *,
    applications_path: Path = APPLICATIONS_PATH,
    catalog_state_path: Path = PROGRAMME_CATALOG_STATE_PATH,
    adapter_health_path: Path = PROGRAMME_ADAPTER_HEALTH_PATH,
    output_path: Path = PUBLISHED_DATA_AUDIT_PATH,
    report_path: Path = PUBLISHED_DATA_AUDIT_REPORT_PATH,
    today: date | None = None,
) -> dict:
    payload = audit_published_data(
        read_json(applications_path).get("applications", []),
        catalog_state=read_json(
            catalog_state_path,
            {"universities": {}},
        ).get("universities", {}),
        adapter_health=read_json(
            adapter_health_path,
            {"universities": {}},
        ).get("universities", {}),
        source_state=read_json(
            APPLICATION_SOURCE_STATE_PATH,
            {"applications": {}},
        ).get("applications", {}),
        today=today,
    )
    write_json(output_path, payload)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_published_data_audit(payload), encoding="utf-8")
    return payload


def render_published_data_audit(payload: dict) -> str:
    summary = payload["summary"]
    rows = []
    for issue in payload["issues"]:
        rows.append(
            "- `{record}` — **{kind}** ({university}, {intake}, closes {closes}) — "
            "{action}".format(
                record=issue["recordId"],
                kind=issue["type"],
                university=issue["universityId"],
                intake=issue["intake"],
                closes=issue["closesAt"],
                action=issue["recommendedAction"],
            )
        )
    issue_rows = "\n".join(rows) or "- No active published-data issues."
    return f"""# Published data audit

Generated for {payload["generatedFor"]}.

- Active issues: {summary["issues"]}
- Universities needing review: {summary["universitiesNeedingReview"]}
- Records quarantined from SEO aggregates: {summary["quarantinedRecords"]}
- Suspicious intake/deadline mappings: {summary["suspiciousIntakeWindows"]}
- Published records missing from a healthy current snapshot: {summary["publishedRecordsMissingFromSnapshot"]}
- Published records changed from a healthy current snapshot: {summary["publishedRecordsChangedFromSnapshot"]}
- Published records with source URL-only changes: {summary["publishedRecordSourceUrlChanges"]}

## Maintenance queue

{issue_rows}
"""


def _suspicious_intake_issue(item: dict) -> dict | None:
    details = item.get("intakeDetails") or {}
    cycle_year = details.get("cycleYear")
    start_month = details.get("startMonth")
    if not cycle_year or not start_month or _has_flexible_entry_exception(item):
        return None
    intake_month_end = date(
        int(cycle_year),
        int(start_month),
        monthrange(int(cycle_year), int(start_month))[1],
    )
    cutoff = intake_month_end + DEADLINE_AFTER_INTAKE_TOLERANCE
    closes_at = date.fromisoformat(item["closesAt"])
    if closes_at <= cutoff:
        return None
    return {
        "type": "suspicious-intake-window",
        "universityId": item["universityId"],
        "recordId": item["id"],
        "intake": item["intake"],
        "nominalIntakeMonth": f"{int(cycle_year):04d}-{int(start_month):02d}",
        "closesAt": item["closesAt"],
        "toleranceCutoff": cutoff.isoformat(),
        "sourceUrl": item["sourceUrl"],
        "recommendedAction": "correct-intake-or-document-flexible-entry",
        "seoDisposition": "quarantine",
    }


def _has_flexible_entry_exception(item: dict) -> bool:
    if item.get("entryPattern") in FLEXIBLE_ENTRY_PATTERNS:
        return True
    text = " ".join(
        str(item.get(field) or "") for field in ("intake", "round", "evidence")
    ).lower()
    return any(marker in text for marker in FLEXIBLE_ENTRY_MARKERS)


def _set_trust_status(statuses: dict[str, str], record_id: str, status: str) -> None:
    current = statuses.get(record_id, "current")
    if TRUST_STATUS_PRIORITY[status] > TRUST_STATUS_PRIORITY[current]:
        statuses[record_id] = status


def _published_window_identity(item: dict) -> str:
    categories = ",".join(sorted(item.get("applicantCategories", []))) or "all"
    return "::".join(
        (
            item["scopeId"],
            item["intake"],
            item.get("round", ""),
            categories,
        )
    )
