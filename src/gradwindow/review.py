from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from .io import read_json, write_json
from .paths import (
    APPLICATIONS_PATH,
    MONITOR_STATE_PATH,
    PREDICTIONS_PATH,
    REPORTS_DIR,
    REVIEW_QUEUE_PATH,
    UNIVERSITIES_PATH,
)
from .review_cycle import forecast_watches, reconcile, workload
from .window_reviews import observation_fingerprint


def _reviewed_deferred_checks(directory: Path, deferred: dict) -> set[str]:
    """Do not recreate a closed task by replaying the same old monitor result.

    A new fetch, a new record version or an unreviewed deferred item must
    still reach the queue. Older archives without fingerprints cannot match.
    """
    resolved = set()
    if not deferred:
        return resolved
    for path in directory.glob("source-reviews-*.json"):
        receipt = read_json(path)
        proofs = receipt.get("observations", {})
        if not proofs or not receipt.get("reviewedBy"):
            continue
        reviewed = datetime.fromisoformat(receipt["reviewedAt"].replace("Z", "+00:00"))
        for group in receipt["groups"]:
            for key in group["recordIds"]:
                if key not in deferred:
                    continue
                record, state = deferred[key]
                if (
                    group["sourceUrl"] == state["url"] == record.get("sourceUrl")
                    and group["contentHashPrefix"] == state["contentHash"][:12]
                    and datetime.fromisoformat(
                        state["checkedAt"].replace("Z", "+00:00")
                    )
                    <= reviewed
                    and proofs.get(key, {}).get("observation")
                    == observation_fingerprint(record)
                ):
                    resolved.add(key)
    return resolved


def generate_review_outputs(
    monitor_path: Path = MONITOR_STATE_PATH,
    universities_path: Path = UNIVERSITIES_PATH,
    review_queue_path: Path = REVIEW_QUEUE_PATH,
    reports_dir: Path = REPORTS_DIR,
    source_state_path: Path | None = None,
    applications_path: Path = APPLICATIONS_PATH,
    predictions_path: Path | None = None,
) -> tuple[Path, dict[str, int]]:
    monitor = read_json(monitor_path)
    universities = read_json(universities_path)["universities"]
    university_map = {item["id"]: item for item in universities}
    existing = read_json(review_queue_path, {"items": []})
    existing_by_id = {
        item["id"]: item.copy()
        for item in existing.get("items", [])
        if item.get("status") in {"pending", "investigating"}
    }
    entries = monitor.get("universities", {})
    now = datetime.now(timezone.utc)
    history_path = review_queue_path.with_name("review-history.json")
    history = read_json(history_path, {})
    states = {}
    application_map = {}

    for university_id, result in entries.items():
        university = university_map[university_id]
        monitor_error_id = f"monitor-error:{university_id}"
        if result.get("changed"):
            item_id = (
                f"content-change:{university_id}:{result.get('contentHash', '')[:12]}"
            )
            review_item = existing_by_id.setdefault(
                item_id,
                {
                    "id": item_id,
                    "type": "content-change",
                    "universityId": university_id,
                    "school": university["school"],
                    "qsRank": university.get("qsRank"),
                    "url": result["url"],
                    "reason": "Official page content changed consistently in two consecutive checks.",
                    "severity": result.get("changeSeverity", "generic"),
                    "detectedAt": result["checkedAt"],
                    "status": "pending",
                },
            )
            review_item["severity"] = result.get(
                "changeSeverity",
                review_item.get("severity", "generic"),
            )
        elif result.get("status") in {"error", "http-error"}:
            existing_by_id.setdefault(
                monitor_error_id,
                {
                    "id": monitor_error_id,
                    "type": "monitor-error",
                    "universityId": university_id,
                    "school": university["school"],
                    "qsRank": university.get("qsRank"),
                    "url": result["url"],
                    "reason": result.get("message")
                    or f"HTTP status {result.get('httpStatus', 'unknown')}",
                    "detectedAt": result["checkedAt"],
                    "status": existing_by_id.get(monitor_error_id, {}).get(
                        "status", "pending"
                    ),
                },
            )
        elif (
            result.get("status") == "ok"
            and (old := existing_by_id.get(monitor_error_id))
            and old["status"] == "pending"
            and not old.get("url")
            and not old.get("detectedAt")
        ):
            # Legacy directory errors predate source URLs and event timestamps.
            existing_by_id.pop(monitor_error_id, None)

    if source_state_path is not None:
        source_state = read_json(source_state_path, {"applications": {}})
        application_map = {
            item["id"]: item
            for item in read_json(applications_path).get("applications", [])
        }
        states = source_state.get("applications", {})
        resolved = _reviewed_deferred_checks(
            review_queue_path.parent,
            {
                key: (application_map[key], state)
                for key, state in states.items()
                if key in application_map
                and state.get("changed")
                and state.get("runStatus") == "deferred"
                and state.get("status") == "ok"
                and state.get("checkedAt")
                and state.get("contentHash")
            },
        )
        for record_id, result in states.items():
            record = application_map.get(record_id)
            if not record:
                continue
            university = university_map[record["universityId"]]
            error_id = f"window-source-error:{record_id}"
            if result.get("changed") and record_id not in resolved:
                item_id = (
                    f"window-source-change:{record_id}:"
                    f"{result.get('contentHash', '')[:12]}"
                )
                review_item = existing_by_id.setdefault(
                    item_id,
                    {
                        "id": item_id,
                        "type": "window-source-change",
                        "universityId": record["universityId"],
                        "recordId": record_id,
                        "school": university["school"],
                        "qsRank": university.get("qsRank"),
                        "url": result["url"],
                        "reason": (
                            "A published application-window source changed "
                            "consistently in two consecutive checks."
                        ),
                        "severity": "deadline",
                        "detectedAt": result["checkedAt"],
                        "status": "pending",
                    },
                )
                review_item["severity"] = "deadline"
            if result.get("status") in {"error", "http-error"}:
                existing_by_id.setdefault(
                    error_id,
                    {
                        "id": error_id,
                        "type": "window-source-error",
                        "universityId": record["universityId"],
                        "recordId": record_id,
                        "school": university["school"],
                        "qsRank": university.get("qsRank"),
                        "url": result["url"],
                        "reason": result.get("message")
                        or f"HTTP status {result.get('httpStatus', 'unknown')}",
                        "detectedAt": result["checkedAt"],
                        "status": existing_by_id.get(error_id, {}).get(
                            "status", "pending"
                        ),
                    },
                )

    pending = reconcile(
        existing_by_id.values(),
        application_map,
        university_map,
        states,
        entries,
        history,
        now.date(),
    )
    watches = existing.get("forecastWatches", [])
    if source_state_path is not None:
        if predictions_path is None and applications_path == APPLICATIONS_PATH:
            predictions_path = PREDICTIONS_PATH
        if predictions_path:
            watches = forecast_watches(
                read_json(predictions_path)["predictions"],
                states,
                application_map,
                now.date(),
            )
    items = sorted(
        pending,
        key=lambda item: (
            item["type"] != "content-change",
            item.get("qsRank") is None,
            item.get("qsRank") or 10_000,
        ),
    )
    queue_payload = {
        "meta": {
            "generatedAt": now.isoformat(),
            "description": (
                "Automatic findings require maintainer review before publication."
            ),
        },
        "items": items,
        "forecastWatches": watches,
    }
    if history.get("archived") or history.get("reviews"):
        write_json(history_path, history)
    if existing.get("items") != items or existing.get("forecastWatches") != watches:
        write_json(review_queue_path, queue_payload)

    summary = {
        "confirmedChanges": sum(item["type"] == "content-change" for item in items),
        "monitorErrors": sum(item["type"] == "monitor-error" for item in items),
        "windowSourceChanges": sum(
            item["type"] == "window-source-change" for item in items
        ),
        "windowSourceErrors": sum(
            item["type"] == "window-source-error" for item in items
        ),
        "pendingReview": len(items),
        **workload(items, watches, now.date()),
    }
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"{date.today().isoformat()}.md"
    report_path.write_text(render_report(monitor, items, summary), encoding="utf-8")
    return report_path, summary


def render_report(monitor: dict, items: list[dict], summary: dict[str, int]) -> str:
    monitor_summary = monitor["meta"]["summary"]
    rows = "\n".join(
        f"| {item.get('qsRank') or '—'} | {item['school']} | "
        f"{item.get('severity', '-')} | {item['type']} | "
        f"[official page]({item['url']}) | {item['reason']} |"
        for item in items
    )
    if not rows:
        rows = "| - | No pending review items | - | - | - | - |"
    return f"""# GradWindow daily report · {date.today().isoformat()}

## Monitor summary

- Checked: {monitor_summary["total"]}
- Directly accessible: {monitor_summary["ok"]}
- Blocked: {monitor_summary["blocked"]}
- Errors: {monitor_summary["errors"]}
- Confirmed content changes: {monitor_summary["changed"]}
- Published-window source changes: {summary["windowSourceChanges"]}
- Published-window source errors: {summary["windowSourceErrors"]}
- Pending review items: {summary["pendingReview"]}

## Review queue

| QS | University | Severity | Type | Source | Reason |
|---:|---|---|---|---|---|
{rows}

Automatic findings are not published as application deadlines until reviewed.
"""
