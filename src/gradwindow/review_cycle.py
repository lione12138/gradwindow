"""Settle monitor alerts against the exact observation that was reviewed.

This module can only write operational files. It cannot approve application dates.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from .window_reviews import observation_fingerprint


def _time(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp if stamp.tzinfo else None
    except (ValueError, AttributeError, TypeError):
        return None


def _last_day(record: dict) -> date | None:
    semantics = record.get("deadlineSemantics", "on")
    if semantics not in ("before", "on"):
        return None
    try:
        end = date.fromisoformat(record["closesAt"])
        start = date.fromisoformat(record["opensAt"])
        last = end - timedelta(days=int(semantics == "before"))
        return last if start <= last else None
    except (KeyError, ValueError, TypeError, OverflowError):
        return None


def _matches(item, record, university):
    key = item.get("recordId")
    kind = item["type"]
    if key:
        if not record or record.get("universityId") != item["universityId"]:
            return False
        allowed = ("window-source-error", "window-source-change")
    else:
        if not university:
            return False
        allowed = ("monitor-error", "content-change")
    if kind not in allowed or not item.get("url") or not _time(item.get("detectedAt")):
        return False
    prefix = f"{kind}:{key or item['universityId']}"
    if kind.endswith("-error"):
        return item["id"] == prefix
    return bool(re.fullmatch(re.escape(prefix) + ":[0-9a-f]{12}", item["id"]))


def _review(item, source, observation, receipts):
    for proof in reversed(receipts.get(item["id"], [])):
        checked = _time(proof.get("checkedAt"))
        if (
            proof.get("reviewedBy")
            and proof.get("reason")
            and proof.get("evidenceUrls")
            and proof.get("sourceUrl") == source
            and proof.get("eventUrl") == item["url"]
            and proof.get("observation") == observation
            and checked
            and checked >= _time(item["detectedAt"])
        ):
            return proof
    return None


def reconcile(items, records, universities, states, entries, history, today):
    """Exhaust every independently decidable alert in one pass. Never edit a review."""
    receipts = {}
    for proof in history.get("reviews", []):
        for alert in proof["events"]:
            receipts.setdefault(alert, []).append(proof)
    archived = history.setdefault("archived", [])
    groups = {
        (
            entry["decision"],
            entry.get("observation"),
            entry["eventUrl"],
            entry["universityId"],
        ): entry
        for entry in archived
        if entry["decision"] == "expired"
    }
    remaining = []
    for item in items:
        key = item.get("recordId")
        uid = item["universityId"]
        record = records.get(key)
        school = universities.get(uid)
        if item.get("status") != "pending" or not _matches(item, record, school):
            remaining.append(item)
            continue
        state = (states.get(key) if key else entries.get(uid)) or {}
        source = record.get("sourceUrl") if key else school.get("admissionsUrl")
        observation = observation_fingerprint(record) if key else None
        proof = _review(item, source, observation, receipts)
        item.pop("followUp", None)
        if proof and proof["decision"] in {"verified", "recovered"}:
            continue
        end = _last_day(record) if key else None
        # Allow one whole UTC day for local cutoffs, including UTC-12.
        if end and end < today - timedelta(days=1):
            group_key = ("expired", observation, item["url"], uid)
            if group_key not in groups:
                entry = {
                    "decision": "expired",
                    "universityId": uid,
                    "recordId": key,
                    "observation": observation,
                    "eventUrl": item["url"],
                    "sourceUrl": source,
                    "lastSubmissionDay": end.isoformat(),
                    "archivedOn": today.isoformat(),
                    "events": {},
                }
                groups[group_key] = entry
                archived.append(entry)
            groups[group_key]["events"].setdefault(item["id"], item["detectedAt"])
            continue
        if (
            item["type"].endswith("-error")
            and (not proof or proof["decision"] == "wait")
            and state.get("status") == "ok"
            and state.get("requestedUrl", state.get("url")) == item["url"] == source
            and state.get("contentHash")
            and not state.get("pendingContentHash")
            and not state.get("truncated")
            and (checked := _time(state.get("checkedAt")))
            and checked >= _time(item["detectedAt"])
            and (not proof or checked > _time(proof["checkedAt"]))
        ):
            archived.append(
                {
                    "decision": "recovered",
                    "universityId": uid,
                    "eventUrl": item["url"],
                    "checkedAt": state["checkedAt"],
                    "contentHash": state["contentHash"],
                    "events": {item["id"]: item["detectedAt"]},
                }
            )
            continue
        if proof and proof["decision"] in {"hold", "wait"}:
            item["followUp"] = {
                k: proof[k] for k in ("decision", "reason", "recheckOn", "evidenceUrls")
            }
        remaining.append(item)
    return remaining


def forecast_watches(predictions, states, records, today):
    """Keep failures and confirmed changes affecting live estimates under observation."""
    watches = {}
    for row in predictions:
        key = row["basedOnRecordId"]
        state = states.get(key, {})
        url = records.get(key, {}).get("sourceUrl")
        if not url or row["closesAt"] < today.isoformat():
            continue
        if state.get("requestedUrl", state.get("url")) != url:
            status = "missing"
        elif state.get("status") == "ok":
            if not state.get("changed"):
                continue
            status = "changed"
        else:
            status = state.get("status", "missing")
        stamp = _time(state.get("checkedAt"))
        delay = 7 if status in {"blocked", "http-error"} else 2
        due = (
            stamp.astimezone(timezone.utc).date() + timedelta(days=delay)
            if stamp
            else today
        )
        watch = watches.setdefault(
            (url, status),
            {
                "url": url,
                "status": status,
                "checkedAt": state.get("checkedAt"),
                "recheckOn": due.isoformat(),
                "predictionIds": [],
            },
        )
        watch["predictionIds"].append(row["id"])
    return list(watches.values())


def workload(items, watches, today):
    scheduled = [r for r in items if r.get("followUp")]
    return {
        "unassigned": len(items) - len(scheduled),
        "scheduled": len(scheduled),
        "due": sum(r["followUp"]["recheckOn"] <= today.isoformat() for r in scheduled),
        "forecastSources": len(watches),
        "forecastRechecksDue": sum(
            w["recheckOn"] <= today.isoformat() for w in watches
        ),
    }


def main():
    from .paths import APPLICATION_SOURCE_STATE_PATH
    from .review import generate_review_outputs

    _, summary = generate_review_outputs(
        source_state_path=APPLICATION_SOURCE_STATE_PATH
    )
    print(summary)


if __name__ == "__main__":
    main()
