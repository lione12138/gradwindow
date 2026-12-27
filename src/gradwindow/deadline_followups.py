"""Watch expiring deadline-only sources without renewing or publishing any dates."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .content import content_fingerprint, extract_main_text, text_contains_target_date
from .http_client import FetchFailure
from .intakes import parse_intake_details
from .io import read_json
from .paths import UNIVERSITIES_PATH
from .shared_openings import _digest, _normalise, _official

_CYCLE = re.compile(
    r"\b(?:spring|summer|autumn|fall|winter|admissions?|applications?|intake|entry|"
    r"academic year|application cycle|deadlines?)(?: for)?:?\s+(20\d{2})\b"
    r"(?:[/–-](?:20)?\d\d)?|"
    r"\b(20\d{2})(?:[/–-](?:20)?\d\d)?\s+(?:academic year|admissions?|applications?|"
    r"deadlines?|intake|entry|cycle)\b",
    re.I,
)


_SPANISH_MONTHS = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()


def _dated_quote(quote, day):
    month = _SPANISH_MONTHS[day.month - 1]
    return text_contains_target_date(quote, day) or bool(
        re.search(rf"\b0?{day.day} de {month} de {day.year}\b", quote, re.I)
    )


def _sentence(text):
    # A closing inline tag can insert a space immediately before a full stop.
    return re.sub(r" +\.(?=\s|$)", ".", _normalise(text))


def _matches(row, text):
    day = date.fromisoformat(row["closesAt"])
    return any(
        proof["sourceUrl"] == row["sourceUrl"]
        and _dated_quote(quote := _sentence(proof["excerpt"]), day)
        and re.search(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", text)
        for proof in row["evidence"]
    )


def _review_body(body, rows):
    """Include a dated admissions banner directly above a portal's main form."""
    text = _sentence(extract_main_text(body))
    if not text or all(_matches(row, text) for row in rows):
        return body
    soup = BeautifulSoup(body, "html.parser")
    main = soup.find("main")
    banner = main.find_previous_sibling() if main else None
    if not banner or banner.name != "section" or banner.has_attr("hidden"):
        return body
    # Do not accept a quote spanning the banner and sign-in instructions.
    # Keep both sections in the cycle check and change fingerprint.
    facts = _sentence(extract_main_text(str(banner)))
    if not all(_matches(row, facts) for row in rows):
        return body
    main.insert(0, banner.extract())
    return str(soup)


def _inspect(source, rows, domains, fetcher):
    url = source["sourceUrl"]
    try:
        parts = urlsplit(url)
        if (
            not _official(url, domains)
            or parts.username is not None
            or parts.port not in (None, 443)
        ):
            return "untrusted"
        page = fetcher(url)
        if page.final_url != url or page.status_code != 200 or page.truncated:
            return "invalid-response"
        body = _review_body(page.body, rows)
        text = _sentence(extract_main_text(body))
        if not text:
            return "empty-page"
        fingerprint = content_fingerprint(body)
    except FetchFailure as error:
        return f"http-{error.status_code}" if error.status_code else "fetch-failed"
    except Exception:
        return "fetch-failed"

    year = max(parse_intake_details(r["intake"])["cycleYear"] for r in rows)
    if any(int(m[1] or m[2]) > year for m in _CYCLE.finditer(text)):
        source.update(status="needs-review", reason="new-cycle")
    elif source["status"] != "needs-review":
        if source.get("baselineHash", fingerprint) != fingerprint:
            source.update(status="needs-review", reason="page-changed")
        elif not all(_matches(r, text) for r in rows):
            source.update(status="needs-review", reason="evidence-mismatch")
        else:
            source.update(
                status="matched", reason="evidence-matched", baselineHash=fingerprint
            )
    return None


def build_followups(deadlines, expiring, previous, today, fetcher, *, limit=24) -> dict:
    """Group by official page. A later successful fetch cannot clear a review."""
    old = {(s["universityId"], s["sourceUrl"]): s for s in previous.get("sources", [])}
    active = {s["universityId"] for s in expiring}
    groups = defaultdict(list)
    for row in deadlines:
        key = row["universityId"], row["sourceUrl"]
        day = date.fromisoformat(row["closesAt"])
        if row.get("deadlineSemantics") == "before":
            day -= timedelta(days=1)
        tracked = row["id"] in old.get(key, {}).get("deadlineIds", [])
        if (key[0] in active and today <= day <= today + timedelta(days=30)) or (
            tracked and today - timedelta(days=30) <= day <= today + timedelta(days=30)
        ):
            groups[key].append((day, row))

    stamp = today.isoformat()
    sources = []
    due = []
    for (uid, url), items in sorted(groups.items()):
        rows = sorted((row for _, row in items), key=lambda r: r["id"])
        last = max(day for day, _ in items).isoformat()
        source = {
            "universityId": uid,
            "sourceUrl": url,
            "status": "pending",
            "reason": "not-checked",
            "checkedOn": None,
            **old.get((uid, url), {}),
            "lastSubmissionDay": last,
            "deadlineIds": [r["id"] for r in rows],
        }
        scope = _digest(rows)
        if source.get("scopeHash") != scope:
            source.update(scopeHash=scope, recheckOn=stamp)
            if source["status"] == "matched":
                source.update(status="pending", reason="scope-changed")
        sources.append(source)
        if source["recheckOn"] <= stamp:
            priority = (source["recheckOn"], last < stamp, last, uid, url)
            due.append((priority, source, rows))

    domains = {
        s["id"]: s["officialDomains"]
        for s in read_json(UNIVERSITIES_PATH)["universities"]
    }
    batch = sorted(due)[: max(0, limit)] if fetcher else []
    for _, source, rows in batch:
        error = _inspect(source, rows, domains.get(source["universityId"], []), fetcher)
        source["checkedOn"] = stamp
        source["recheckOn"] = (today + timedelta(days=1 if error else 7)).isoformat()
        source.pop("lastError", None)
        if error:
            source["lastError"] = error
            if source["status"] != "needs-review":
                source.update(status="unavailable", reason=error)

    return {
        "due": len(due),
        "checked": len(batch),
        "deferred": len(due) - len(batch),
        "needsReview": sum(s["status"] == "needs-review" for s in sources),
        "unavailable": sum("lastError" in s for s in sources),
        "sources": sources,
    }
