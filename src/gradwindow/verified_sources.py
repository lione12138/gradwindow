"""Independent checks for already published observations. Never promotes a date."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .discovery import same_official_domain
from .io import read_json
from .paths import OPS_DIR, UNIVERSITIES_PATH
from .programme_adapters import ucl
from .programme_adapters.ucl_windows import confirmed_period
from .window_reviews import observation_fingerprint

PATH = OPS_DIR / "window-source-checks.json"
# A 555-course rotation with 24 checks/day and smaller directory-refresh days
# needs about 27 days. Never extend the interval on a blocked or deferred read.
MAX_AGE = timedelta(days=30)


def _instant(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else None
    except (ValueError, AttributeError, TypeError, OverflowError):
        return None


def _day(value):
    stamp = _instant(value)
    return stamp.date() if stamp else None


def _fresh(checked, today):
    return checked is not None and checked <= today < checked + MAX_AGE


def load_checks(path=PATH):
    schools = {
        r["id"]: r["officialDomains"]
        for r in read_json(UNIVERSITIES_PATH)["universities"]
    }
    result = {}
    for proof in read_json(path, {"checks": []})["checks"]:
        domains = schools[proof["universityId"]]
        links = [
            proof["sourceUrl"],
            *(v["sourceUrl"] for v in proof.get("evidence", [])),
        ]
        for url in links:
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or parsed.username is not None
                or not same_official_domain(url, domains)
            ):
                raise ValueError(
                    f"Untrusted verification source for {proof['universityId']}"
                )
        if (
            not proof["reviewedBy"].strip()
            or not _day(proof["checkedAt"])
            or not proof["observations"]
            or not proof.get("programmeId")
            or not proof.get("title")
            or proof.get("method") not in {"reviewed-schedule", "official-course-panel"}
        ):
            raise ValueError("Incomplete source verification")
        for key in proof["observations"]:
            if key in result:
                raise ValueError(f"Duplicate source verification for {key}")
            result[key] = proof
    return result


def _bound(record, proof, today):
    return (
        proof
        and proof.get("reviewedBy")
        and record["universityId"] == proof.get("universityId")
        and record.get("scopeType") == "programme"
        and record["scopeId"] == proof.get("programmeId")
        and record.get("sourceUrl") == proof.get("sourceUrl")
        and proof.get("observations", {}).get(record["id"])
        == observation_fingerprint(record)
        and _fresh(_day(proof.get("checkedAt")), today)
    )


def ucl_evidence(record, state, proof, today):
    """Return the most recent matching observation for audit and refresh scheduling."""
    # Opt in only for sources with independently scoped checks. HTTP 403
    # cannot establish either the presence or the removal of an application.
    if record["universityId"] != ucl.UNIVERSITY_ID:
        return None
    url = record.get("sourceUrl", "")
    pid = record.get("scopeId")
    programme = state.get("programmes", {}).get(pid, {})
    if not (
        url.startswith(ucl.CATALOG_URL.rstrip("/") + "/")
        and record.get("scopeType") == "programme"
        and record.get("applicationUrl") == url + "#apply"
        and record.get("round") == "Application period"
        and record.get("deadlineSemantics", "on") == "on"
        and programme.get("availableIntakes") == [record.get("intake")]
        and len(record.get("applicantCategories", [])) == 1
        and programme.get("name")
    ):
        return None
    adapter = state.get("adapterState", {})
    current = (
        adapter.get("catalogueCheckpoint", {})
        .get("catalogue", {})
        .get("programmes", [])
    )
    if not any(
        row.get("id") == pid
        and row.get("source_url") == url
        and row.get("name") == programme["name"]
        and row.get("available_intakes") == [record["intake"]]
        for row in current
    ):
        return None
    entry = adapter.get("detailMonitor", {}).get(url, {})
    # A more recent contradictory or unparseable course page invalidates
    # the manual check. Only a transport failure says nothing about dates.
    manual = None
    if (
        _bound(record, proof, today)
        and proof.get("method") == "official-course-panel"
        and proof.get("intake") == record["intake"]
        and set(proof.get("periods", {}))
        in ({"all"}, {"requires-uk-study-visa", "does-not-require-uk-study-visa"})
        and ucl.programme_name_key(proof.get("title", ""))
        == ucl.programme_name_key(programme["name"])
        and proof.get("periods", {}).get(record["applicantCategories"][0])
        == [record["opensAt"], record["closesAt"]]
    ):
        manual = proof["checkedAt"]
    if entry.get("status") == "fetch-failed" and entry.get("httpStatus") == 403:
        if "invalidatedAt" in entry:
            prior = _instant(entry["invalidatedAt"])
            if not manual or not prior or prior >= _instant(manual):
                return None
        entry = entry.get("lastExact") or {}
    attempted = _instant(entry.get("attemptedAt"))
    observed = _instant(entry.get("checkedAt")) or attempted
    if manual and (
        not entry
        or (attempted and observed and max(attempted, observed) < _instant(manual))
    ):
        return "reviewed-page", manual
    checked = entry.get("checkedAt")
    if _fresh(_day(checked), today) and confirmed_period(record, programme, entry):
        return "course-detail", checked
    return None


def _catalogue_gap(record, state, monitor, proof, today):
    # A catalogue-only pass is not evidence of removal. A positively
    # conflicting intake-specific window still goes to ordinary reconciliation.
    if not (
        _bound(record, proof, today)
        and proof.get("method") == "reviewed-schedule"
        and proof.get("reason")
        and proof.get("evidence")
        and all(v.get("excerpt", "").strip() for v in proof["evidence"])
        and any(v["sourceUrl"] == record["sourceUrl"] for v in proof["evidence"])
        and monitor.get("status") == "ok"
        and monitor.get("httpStatus") == 200
        and not monitor.get("truncated")
        and monitor.get("contentHash") == proof.get("monitorHash")
        and proof.get("monitorHash")
        and _fresh(_day(monitor.get("checkedAt")), today)
    ):
        return False
    pid = record["scopeId"]
    program = state.get("programmes", {}).get(pid)
    if (
        not program
        or program.get("name") != proof.get("title")
        or program.get("parseStatus")
        not in {"no-deadline", "catalogue-only", "incomplete"}
    ):
        return False
    matched = [
        (k, v) for k, v in state["windows"].items() if v.get("programmeId") == pid
    ]
    if not matched:
        return state.get("windowStatus") == "monitoring"
    # A yearless catalogue entry can corroborate the closing day but
    # cannot independently supply the intake year or opening.
    return all(
        not row.get("opensAt")
        and row.get("closesAt") == record["closesAt"]
        and bool(proof.get("partialIntake"))
        and row.get("deadlineSemantics", "on") == record.get("deadlineSemantics", "on")
        and row.get("intake") == proof.get("partialIntake")
        and name.rsplit("::", 1)[-1] == ",".join(sorted(record["applicantCategories"]))
        for name, row in matched
    )


def corroboration(record, state, monitor, proof, today, *, missing=False):
    if (
        not record.get("sourceUrl")
        or record.get("closesAt", "") < today.isoformat()
        or monitor.get("url") != record["sourceUrl"]
        or monitor.get("requestedUrl", monitor.get("url")) != record["sourceUrl"]
        or monitor.get("recordId") != record["id"]
        or monitor.get("universityId") != record["universityId"]
        or monitor.get("changed")
        or monitor.get("changeDetected")
        or monitor.get("pendingContentHash")
    ):
        return None
    if missing:
        if not _catalogue_gap(record, state, monitor, proof, today):
            return None
        method, checked = "reviewed-schedule", proof["checkedAt"]
    elif monitor.get("status") == "blocked" and monitor.get("httpStatus") == 403:
        found = ucl_evidence(record, state, proof, today)
        if not found:
            return None
        method, checked = found
    else:
        return None
    return {
        "method": method,
        "checkedAt": checked,
        "expiresOn": (_day(checked) + MAX_AGE).isoformat(),
    }
