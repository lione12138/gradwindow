from __future__ import annotations

import concurrent.futures
import hashlib
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path

from .content import evidence_matches_target_dates
from .evidence_store import evidence_snapshot_exists, write_evidence_snapshots
from .io import read_json, write_json
from .monitor import check_university, summarize_monitor_results
from .paths import (
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    EVIDENCE_DIR,
    REVIEW_QUEUE_PATH,
)
from .schedule_renewal import reviewed_range, schedule_watches
from .ubc_source_monitor import is_ubc_programme_source, ubc_source_change
from .verified_sources import _day, load_checks
from .window_reviews import window_reviews

DEFAULT_MAX_SOURCE_URLS = 400


def _select_urls(ordered, limit, watches, today):
    """Give due retries up to a quarter of the budget. Keep oldest-first rotation."""
    if limit is None:
        return set(ordered)
    due = {w["url"] for w in watches if w["recheckOn"] <= today}
    priority = [url for url in ordered if url in due][: max(0, limit // 4)]
    return set(list(dict.fromkeys(priority + ordered))[: max(0, limit)])


def _recovery_watches(applications, previous, today):
    """Revisit interrupted sources in the existing retry budget, once per URL.

    A retry schedules a normal fetch. It never clears an alert or authorizes
    a new fingerprint. Prolonged outages fall back to the ordinary rotation.
    """
    seen = set()
    for row in applications:
        url = row["sourceUrl"]
        if url in seen or not (prior := previous.get(url)):
            continue
        if not (
            prior.get("status") in {"blocked", "error", "http-error"}
            or prior.get("pendingContentHash")
        ):
            continue
        closes = row.get("closesAt", "")
        if closes < today.isoformat() or (
            closes == today.isoformat() and row.get("deadlineSemantics") == "before"
        ):
            continue
        seen.add(url)
        last = _day(prior.get("checkedAt"))
        success = _day(prior.get("lastSuccessfulAt"))
        if (
            prior.get("contentHash")
            and last
            and success
            and today - timedelta(days=7) <= success <= last < today
        ):
            yield {"url": url, "recheckOn": (last + timedelta(days=1)).isoformat()}


def _rechecks(queue, applications, previous, reviews=None, *, checks=None, today=None):
    watches = list(queue.get("forecastWatches", []))
    if today:
        watches.extend(_recovery_watches(applications, previous, today))
    if checks:
        watches.extend(
            schedule_watches(applications, previous, checks, today or date.today())
        )
    urls = {record["id"]: record["sourceUrl"] for record in applications}
    for key, review in (reviews or {}).items():
        url = urls.get(key)
        due = review.recheck_on.isoformat()
        if (
            review.action == "hold"
            and url
            and str(review.source_url) == url
            and ((previous.get(url) or {}).get("checkedAt") or "")[:10] < due
        ):
            watches.append({"url": url, "recheckOn": due})
    for alert in queue.get("items", []):
        url = urls.get(alert.get("recordId"))
        due = alert.get("followUp", {}).get("recheckOn")
        if (
            url
            and due
            and ((previous.get(url) or {}).get("checkedAt") or "")[:10] < due
        ):
            watches.append({"url": url, "recheckOn": due})
    return watches


def monitor_application_sources(
    applications_path: Path = APPLICATIONS_PATH,
    state_path: Path = APPLICATION_SOURCE_STATE_PATH,
    evidence_dir: Path | None = None,
    workers: int = 8,
    max_urls: int | None = DEFAULT_MAX_SOURCE_URLS,
    progress_callback: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    if evidence_dir is None:
        evidence_dir = (
            EVIDENCE_DIR
            if applications_path == APPLICATIONS_PATH
            else state_path.parent / "evidence"
        )
    applications = read_json(applications_path)["applications"]
    old_state = read_json(state_path, {"applications": {}})
    old_entries = old_state.get("applications", {})
    records_by_url: dict[str, list[dict]] = {}
    for record in applications:
        records_by_url.setdefault(record["sourceUrl"], []).append(record)

    previous_by_url = {
        url: _previous_result(records, old_entries)
        for url, records in records_by_url.items()
    }
    ordered_urls = sorted(
        records_by_url,
        key=lambda url: (
            bool((previous_by_url[url] or {}).get("checkedAt")),
            (previous_by_url[url] or {}).get("checkedAt", ""),
            url,
        ),
    )
    deferred_at = datetime.now(timezone.utc).isoformat()
    watches = []
    checks = {}
    if (
        applications_path == APPLICATIONS_PATH
        and state_path == APPLICATION_SOURCE_STATE_PATH
    ):
        checks = load_checks()
        watches = _rechecks(
            read_json(REVIEW_QUEUE_PATH, {}),
            applications,
            previous_by_url,
            window_reviews(
                [row for row in applications if row["closesAt"] >= deferred_at[:10]]
            ),
            checks=checks,
            today=date.fromisoformat(deferred_at[:10]),
        )
    selected_urls = _select_urls(ordered_urls, max_urls, watches, deferred_at[:10])

    results_by_url: dict[str, dict] = {
        url: _deferred_result(url, previous_by_url[url], deferred_at)
        for url in records_by_url
        if url not in selected_urls
    }
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {}
        for url in ordered_urls:
            if url not in selected_urls:
                continue
            records = records_by_url[url]
            previous = previous_by_url[url]
            check = check_university
            if is_ubc_programme_source(url, records):
                check = partial(check_university, source_change=ubc_source_change)
            future = executor.submit(
                check,
                {
                    "homepageUrl": url,
                    "evidenceRecords": records,
                    "evidenceDates": sorted(
                        {
                            value
                            for record in records
                            for value in (
                                record.get("opensAt"),
                                record.get("closesAt"),
                            )
                            if value
                        }
                    ),
                },
                previous,
                True,
            )
            future_map[future] = url
        completed = 0
        for future in concurrent.futures.as_completed(future_map):
            url = future_map[future]
            try:
                results_by_url[url] = future.result()
            except Exception as exc:
                results_by_url[url] = {
                    "url": url,
                    "checkedAt": datetime.now(timezone.utc).isoformat(),
                    "status": "error",
                    "message": str(exc)[:240],
                    "changed": False,
                }
            results_by_url[url]["runStatus"] = "checked"
            results_by_url[url].pop("deferredAt", None)
            completed += 1
            if progress_callback is not None:
                progress_callback(completed, len(selected_urls))

    entries = {}
    evidence_snapshots = []
    for record in applications:
        result = dict(results_by_url[record["sourceUrl"]])
        scoped = result.pop("evidenceByRecord", None)
        context = result.pop(
            "evidenceContext",
            {
                "excerpt": result.pop("evidenceExcerpt", ""),
                "contentSelector": "main|article|[role=main]|body",
                "matchedTextBefore": "",
                "matchedText": "",
                "matchedTextAfter": "",
            },
        )
        if scoped is not None:
            context = scoped.get(record["id"])
        if result.get("url") != record["sourceUrl"]:
            result["requestedUrl"] = record["sourceUrl"]
        else:
            result.pop("requestedUrl", None)
        result["recordId"] = record["id"]
        result["universityId"] = record["universityId"]
        entries[record["id"]] = result
        if context is None:
            continue
        excerpt = context["excerpt"]
        if result.get("runStatus") == "checked" and result["status"] == "ok":
            target_dates = [value for value in _evidence_target_dates(record) if value]
            if target_dates and not evidence_matches_target_dates(
                excerpt,
                target_dates,
            ):
                context_excerpt = "\n".join(
                    value
                    for value in (
                        context["matchedTextBefore"],
                        context["matchedText"],
                        context["matchedTextAfter"],
                    )
                    if value
                )
                proof = checks.get(record["id"])
                if evidence_matches_target_dates(context_excerpt, target_dates):
                    excerpt = context_excerpt
                    context["excerpt"] = context_excerpt
                elif proof and reviewed_range(record, proof, result, excerpt):
                    pass
                elif proof and reviewed_range(record, proof, result, context_excerpt):
                    excerpt = context_excerpt
                    context["excerpt"] = context_excerpt
                elif evidence_snapshot_exists(
                    evidence_dir,
                    record["universityId"],
                    record["id"],
                ):
                    continue
                else:
                    excerpt = ""
            evidence_snapshots.append(
                {
                    "recordId": record["id"],
                    "universityId": record["universityId"],
                    "sourceUrl": record["sourceUrl"],
                    "finalUrl": result["url"],
                    "capturedAt": result["checkedAt"],
                    # The excerpt is from this fetch even while confirmation
                    # of the new monitor baseline is still pending.
                    "contentHash": result.get("pendingContentHash")
                    or result.get("contentHash"),
                    "contentType": result.get("contentType"),
                    "bytesRead": result.get("bytesRead"),
                    "truncated": result.get("truncated", False),
                    "excerpt": excerpt,
                    "excerptHash": hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
                    "contentSelector": context["contentSelector"],
                    "matchedTextBefore": context["matchedTextBefore"],
                    "matchedText": context["matchedText"],
                    "matchedTextAfter": context["matchedTextAfter"],
                }
            )

    summary = summarize_monitor_results(entries)
    summary["checked"] = sum(
        item.get("runStatus") == "checked" for item in entries.values()
    )
    summary["deferred"] = sum(
        item.get("runStatus") == "deferred" for item in entries.values()
    )
    write_evidence_snapshots(evidence_dir, evidence_snapshots)
    write_json(
        state_path,
        {
            "meta": {
                "checkedAt": datetime.now(timezone.utc).isoformat(),
                "uniqueSourcePages": len(records_by_url),
                "uniqueSourcePagesChecked": len(selected_urls),
                "uniqueSourcePagesDeferred": len(records_by_url) - len(selected_urls),
                "runStatus": (
                    "complete"
                    if len(selected_urls) == len(records_by_url)
                    else "partial"
                ),
                "summary": summary,
            },
            "applications": entries,
        },
    )
    return summary


def _previous_result(records: list[dict], old_entries: dict[str, dict]) -> dict | None:
    previous = [
        old_entries[record["id"]]
        for record in records
        if record["id"] in old_entries
        and old_entries[record["id"]].get(
            "requestedUrl", old_entries[record["id"]].get("url", record["sourceUrl"])
        )
        == record["sourceUrl"]
    ]
    return max(previous, key=lambda item: item.get("checkedAt", ""), default=None)


def _deferred_result(url: str, previous: dict | None, deferred_at: str) -> dict:
    if previous is None:
        return {
            "url": url,
            "status": "deferred",
            "changed": False,
            "firstSeenAt": deferred_at,
            "runStatus": "deferred",
            "deferredAt": deferred_at,
            "message": "Deferred by the bounded source-monitor rotation.",
        }
    return {
        **previous,
        "runStatus": "deferred",
        "deferredAt": deferred_at,
    }


def _evidence_target_dates(record: dict) -> tuple[str | None, ...]:
    if "configured cycle-default opening date" in record.get("evidence", ""):
        return (record.get("closesAt"),)
    return (record.get("opensAt"), record.get("closesAt"))
