"""Independent checks for already published observations. Never promotes a date."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .discovery import same_official_domain
from .io import read_json
from .paths import OPS_DIR, PROGRAMS_PATH, UNIVERSITIES_PATH
from .programme_adapters import sydney, ucl
from .programme_adapters.ucl_windows import confirmed_period
from .schedule_dates import schedule_dates_match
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


def load_checks(path=PATH, *, programs_path=PROGRAMS_PATH):
    schools = {
        r["id"]: r["officialDomains"]
        for r in read_json(UNIVERSITIES_PATH)["universities"]
    }
    result = {}
    programmes = None
    for proof in read_json(path, {"checks": []})["checks"]:
        domains = schools[proof["universityId"]]
        links = [
            proof["sourceUrl"],
            *(v["sourceUrl"] for v in proof.get("evidence", [])),
            *(
                row["sourceUrl"]
                for row in proof.get("reviewedCatalogueRows", {}).values()
            ),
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
        if "curatedProgramme" in proof:
            # An independently reviewed programme may never have appeared in
            # this adapter's catalogue. Bind that exception to the approved
            # programme as well as the observation, never to a missing ID alone.
            if programmes is None:
                programmes = {p["id"]: p for p in read_json(programs_path)["programs"]}
            current = programmes.get(proof["programmeId"])
            if (
                not current
                or current != proof["curatedProgramme"]
                or current["universityId"] != proof["universityId"]
                or current["name"] != proof["title"]
            ):
                continue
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


def _other_periods(record, program, matched, proof):
    """Only the exact catalogue context examined during the manual review."""
    if (
        not matched
        or not proof.get("reviewedCatalogueRows")
        or dict(matched) != proof["reviewedCatalogueRows"]
    ):
        return False
    if program.get("parseStatus") == "incomplete" and len(matched) == 4:
        return program.get("windowCount") == 4 and sydney.confirmed_next_course_year(
            record, matched, proof
        )
    if program.get("parseStatus") == "incomplete" and len(matched) == 1:
        # A yearless table never establishes the cycle. An independently
        # reviewed schedule can survive only this exact, matching row.
        key, row = matched[0]
        intake, _, year = record.get("intake", "").rpartition(" ")
        estimate = f"{year} (estimated cycle)"
        expected = "::".join(
            (
                record["scopeId"],
                estimate,
                record.get("round", ""),
                ",".join(sorted(record["applicantCategories"])),
            )
        )
        return (
            bool(intake.strip())
            and len(year) == 4
            and year.startswith("20")
            and year.isdigit()
            and key == expected
            and row.get("opensAtBasis") == "inferred-cycle-year"
            and row.get("intake") == estimate
            and bool(row.get("sourceUrl"))
            and row["sourceUrl"] != record["sourceUrl"]
            and row.get("opensAt") == record["opensAt"]
            and row.get("closesAt") == record["closesAt"]
            and row.get("deadlineSemantics", "on")
            == record.get("deadlineSemantics", "on")
        )
    if program.get("parseStatus") == "recurring-policy":
        # A policy is never evidence of an exact date. Allow a separately
        # checked schedule only while the policy agrees on both endpoints.
        return all(
            row.get("opensAtBasis") == "official-recurring-policy"
            and row.get("intake") == record["intake"]
            and row.get("opensAt") == record["opensAt"]
            and row.get("closesAt") == record["closesAt"]
            and row.get("deadlineSemantics", "on")
            == record.get("deadlineSemantics", "on")
            for _, row in matched
        )
    return program.get("parseStatus") == "parsed" and all(
        row.get("intake")
        and row["intake"] != record["intake"]
        and row.get("sourceUrl") == record["sourceUrl"]
        and row.get("closesAt")
        and row["closesAt"] < min(record["opensAt"], record["verifiedAt"])
        for _, row in matched
    )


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
    if not isinstance(state.get("windows"), dict) or not isinstance(
        state.get("programmes"), dict
    ):
        return False
    program = state["programmes"].get(pid)
    matched = [
        (k, v) for k, v in state["windows"].items() if v.get("programmeId") == pid
    ]
    if "curatedProgramme" in proof:
        curated = proof["curatedProgramme"]
        return (
            not program
            and not matched
            and curated.get("id") == pid
            and curated.get("universityId") == record["universityId"]
            and curated.get("name") == proof.get("title")
            and bool(curated.get("sourceUrl"))
        )
    if not program or program.get("name") != proof.get("title"):
        return False
    if "reviewedCatalogueRows" in proof:
        return _other_periods(record, program, matched, proof)
    if program.get("parseStatus") not in {
        "no-deadline",
        "catalogue-only",
        "incomplete",
    }:
        return False
    if not matched:
        # A different programme may have a closing date but no opening.
        # Never use that school-level flag to complete a partial course row.
        if state.get("windowStatus") == "needs-opening-date":
            return (
                state.get("catalogueStatus") == "ok"
                and proof.get("reviewedPartialCatalogue") is True
                and (
                    program.get("parseStatus") == "no-deadline"
                    or (
                        program.get("parseStatus") == "catalogue-only"
                        and any(
                            part["sourceUrl"] == record["sourceUrl"]
                            and schedule_dates_match(
                                part["excerpt"], [record["opensAt"], record["closesAt"]]
                            )
                            for part in proof["evidence"]
                        )
                    )
                )
                and program.get("windowCount") == 0
                and schedule_dates_match(
                    " … ".join(v["excerpt"] for v in proof["evidence"]),
                    [record["opensAt"], record["closesAt"]],
                )
            )
        return state.get("windowStatus") == "monitoring" or (
            state.get("windowStatus") == "partial"
            and program.get("parseStatus") == "no-deadline"
            and proof.get("reviewedPartialCatalogue") is True
        )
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
