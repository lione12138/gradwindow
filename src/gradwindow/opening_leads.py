"""Spot newly stated openings on reviewed pages. Leads never change published records."""

import re
from datetime import date
from math import ceil
from urllib.parse import urlsplit

from .content import MONTH_TOKENS, extract_main_text, text_contains_target_date
from .http_client import DEFAULT_USER_AGENT, FetchFailure, fetch_page
from .shared_openings import _official

_MONTHS = {name: i for i, names in enumerate(MONTH_TOKENS, 1) for name in names}
_OPEN = re.compile(
    r"\b(?:applications?(?: for (?:[a-z]+ )?20\d\d(?: entry| intake)?)? "
    r"(?:(?:will )?open(?:s|ed)?|opening date)|opening date for applications)"
    r"(?: on| from)?\s*[:\-]?\s*"
    r"(?:(?P<day>\d{1,2})(?:st|nd|rd|th)? (?P<month>[a-z]+)\.?,? (?P<year>20\d\d)"
    r"|(?P<mon>[a-z]+)\.? (?P<d>\d{1,2})(?:st|nd|rd|th)?,? (?P<y>20\d\d)"
    r"|(?P<iso>20\d\d-\d\d-\d\d))(?!\w)"
    r"|(?:申请开放日期|申请开始时间|开放申请时间|开放申请日期)\s*[:：]?\s*"
    r"(?P<cy>20\d\d)年(?P<cm>\d{1,2})月(?P<cd>\d{1,2})日",
    re.I,
)


def _opening(match):
    if match["iso"]:
        return date.fromisoformat(match["iso"])
    if match["cy"]:
        return date(int(match["cy"]), int(match["cm"]), int(match["cd"]))
    month = _MONTHS[(match["month"] or match["mon"]).lower()]
    return date(
        int(match["year"] or match["y"]), month, int(match["day"] or match["d"])
    )


def daily_pages(groups, today):
    """For a stable list, cover every page once per rotation, at most 18 per day."""
    period = max(7, ceil(len(groups) / 18))
    return groups[today.toordinal() % period :: period]


def _read(url):
    return fetch_page(url, user_agent=DEFAULT_USER_AGENT, timeout=8, attempts=1)


def _scan(group, closing, domains, fetch):
    url = group["sourceUrl"]
    try:
        parts = urlsplit(url)
        if (
            not _official(url, domains)
            or parts.username is not None
            or parts.port not in (None, 443)
        ):
            return {"status": "untrusted"}
        if parts.path.lower().endswith((".pdf", ".jpg", ".png", ".jpeg")):
            return {"status": "non-html"}
        page = fetch(url)
        if page.final_url != url or page.status_code != 200 or page.truncated:
            return {"status": "unavailable"}
        if page.content_type.split(";")[0].strip().lower() not in (
            "text/html",
            "application/xhtml+xml",
        ):
            return {"status": "non-html"}
        text = " ".join(extract_main_text(page.body).split())
    except (FetchFailure, OSError, ValueError):
        return {"status": "unavailable"}
    days = {closing[k] for k in group["deadlineIds"]}
    visible = {day for day in days if text_contains_target_date(text, day)}
    if not visible:
        return {"status": "check-deadline"}
    # One page may describe several intakes and applicant groups. Never bind a
    # date to an individual programme or replace an existing deadline automatically.
    leads = {}
    for m in _OPEN.finditer(text):
        if re.search(
            r"\b(?:scholarship|bursary|funding|accommodation|visa|housing|grant)\b[^.!?]{0,60}$",
            text[max(0, m.start() - 80) : m.start()],
            re.I,
        ):
            continue
        try:
            start = _opening(m)
        except (KeyError, ValueError):
            continue
        if start < max(visible):
            leads.setdefault(
                start.isoformat(), text[max(m.start() - 50, 0) : m.end() + 75]
            )
        if len(leads) >= 5:
            break
    if not leads:
        return {"status": "no-lead"}
    return {
        "status": "review",
        "possibleOpenings": sorted(leads),
        "excerpts": [leads[k] for k in sorted(leads)],
        "visibleDeadlineIds": [
            k for k in group["deadlineIds"] if closing[k] in visible
        ],
    }


def scan_pages(groups, deadlines, schools, fetch=_read):
    domains = {s["id"]: s["officialDomains"] for s in schools}
    closing = {r["id"]: date.fromisoformat(r["closesAt"]) for r in deadlines}
    return [
        group | _scan(group, closing, domains.get(group["universityId"], []), fetch)
        for group in groups
    ]
