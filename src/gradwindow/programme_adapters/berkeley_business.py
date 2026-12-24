"""Berkeley Haas part-time MBA applications use their own portal and schedules."""

import re
from collections.abc import Callable
from datetime import date, datetime

from .base import DiscoveredProgramme, DiscoveredWindow

_EXEC = "https://mbaforexecs.haas.berkeley.edu/admissions"
_EVENING = "https://ewmba.haas.berkeley.edu/admissions"
_SCOPE = _EVENING + "/caladvantage"
_PORTAL = "https://applynow.haas.berkeley.edu/apply/"
_ROUTES = {
    "executive-mba": (
        _EXEC,
        _EXEC + "/emba-faq",
        _EXEC + "/international-application",
        "Berkeley MBA for Executives Program",
    ),
    "evening-and-weekend-mba": (
        _EVENING,
        _EVENING + "/faq",
        _EVENING + "/part-time-mba-international-applicants",
        "Berkeley Haas Evening & Weekend MBA Program",
    ),
}
BUSINESS_URLS = (_SCOPE, *(url for route in _ROUTES.values() for url in route[:3]))
_Read = Callable[[str], tuple[str, set[str]]]


def _rounds(text: str, year: int, label: str = "Deadline") -> list[date]:
    entries = re.findall(
        rf"Round (\d+) {label}: ([A-Za-z]+ \d{{1,2}}, 20\d{{2}})", text
    )
    if [number for number, _ in entries] != ["1", "2", "3"]:
        return []
    try:
        days = [datetime.strptime(day, "%B %d, %Y").date() for _, day in entries]
    except ValueError:
        return []
    if [day.year for day in days] != [year - 1, year, year]:
        return []
    return days if days == sorted(set(days)) else []


def enrich_business(programme: DiscoveredProgramme, slug: str, read: _Read) -> bool:
    """Use only individually corroborated rounds for the two part-time MBAs."""
    if (
        slug not in _ROUTES
        or programme.degree_type != "MBA"
        or programme.source_url.rstrip("/")
        != f"https://grad.berkeley.edu/program/{slug}"
        or len(programme.windows) != 1
        or programme.windows[0].intake != "Fall admission"
        or programme.windows[0].opens_at
    ):
        return False
    admissions, faq, international, name = _ROUTES[slug]
    text, links = read(admissions)
    if not {_PORTAL, faq, international} <= links:
        return False
    if admissions == _EVENING:
        scope, targets = read(_SCOPE)
        if (
            _SCOPE not in links
            or admissions not in targets
            or "There are three Application Deadlines" not in scope
            or "Evening & Weekend MBA Application Deadlines" not in text
        ):
            return False
        cycles = re.findall(
            r"Evening & Weekend MBA Program for Fall (20\d{2}) enrollment", scope, re.I
        )
    else:
        cycles = re.findall(
            r"three application rounds for the cohort entering in Fall (20\d{2})",
            text,
            re.I,
        )
    if len(cycles) != 1:
        return False
    year = int(cycles[0])
    days = _rounds(text, year)
    # The directory reports May 31 for both MBAs. It is not a numbered round.
    # Require the same year and do not silently override other directory changes.
    if not days or programme.windows[0].closes_at not in {
        f"{year}-05-31",
        days[-1].isoformat(),
    }:
        return False
    restriction = read(international)[0]
    if (
        f"{name} is a part-time program, we are unable to assist with student visas"
        not in restriction
        or "We cannot issue an F-1 student visa." not in restriction
        or re.search(r"\b(?:deadlines?|rounds?)\b", restriction, re.I)
    ):
        return False

    # The standalone Evening & Weekend FAQ and the main page disagree on round 1.
    # Compare each round separately, retaining its original number.
    label = "Application submitted by" if admissions == _EVENING else "Deadline"
    confirmed = _rounds(read(faq)[0], year, label)
    if not confirmed or (admissions == _EVENING and _rounds(text, year, label) != days):
        return False
    windows = [
        DiscoveredWindow(
            round=f"Round {i}",
            intake=f"Fall {year}",
            applicant_categories=["no-f1-sponsorship-required"],
            closes_at=day.isoformat(),
            source_url=admissions,
        )
        for i, day in enumerate(days, 1)
        if day == confirmed[i - 1]
    ]
    if not windows:
        return False
    programme.windows = windows
    programme.application_url = _PORTAL
    deadlines = ". ".join(f"{w.round} Deadline: {w.closes_at}" for w in windows)
    cycle_source = _SCOPE if admissions == _EVENING else admissions
    programme.deadline_text = (
        f"{name} for Fall {year} ({cycle_source}). {deadlines} ({admissions}, {faq}). "
        f"The programme cannot issue an F-1 student visa ({international})."
    )
    return True
