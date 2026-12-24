"""UC Berkeley fifth-year admissions and space-available MPH deadlines."""

from __future__ import annotations

import re
from datetime import datetime

from .base import DiscoveredProgramme
from .berkeley_dates import (
    GRAD_REQUIREMENTS,
    _division_opening,
    _one_match,
    _parse_date,
    _set_exact,
)

ME_URL = "https://me.berkeley.edu/graduate/fifth-year-application/"
STATS_URL = "https://statistics.berkeley.edu/academics/masters/5thyearmasters"
MPH_URL = "https://publichealth.berkeley.edu/admissions/on-campus"
WATCH_URLS = (ME_URL, STATS_URL, MPH_URL)

_ME = "mechanical-engineering-5th-year-ms-for-ucb-students-only"
_STATS = "statistics-and-data-science-5th-year-ma-for-ucb-students-only"
_MPH_ROUTES = {
    "public-health-mph-food-nutrition-and-population-health-11-month": (
        "Summer",
        "Food, Nutrition and Population Health (11-month and 2-Year MPH)",
    ),
    "public-health-mph-food-nutrition-and-population-health-2-year": (
        "Fall",
        "Food, Nutrition and Population Health (11-month and 2-Year MPH)",
    ),
    "public-health-mph-interdisciplinary-11-month": (
        "Summer",
        "Interdisciplinary (11-month MPH)",
    ),
}


def enrich_internal(programme: DiscoveredProgramme, slug: str, read) -> bool:
    """Require the fifth-year restriction and graduation terms, where applicable."""
    if slug not in {_ME, _STATS} or len(programme.windows) != 1:
        return False
    window = programme.windows[0]
    if window.intake != "Fall admission" or window.opens_at is not None:
        return False

    if slug == _ME:
        url = ME_URL
        text, links = read(url)
        category = "berkeley-me-undergraduates"
        cycle = _one_match(r"for Fall (20\d{2}) admissions", text)
        limit = _one_match(
            r"The 5th Year B\.S\./M\.S\. program is exclusively reserved for "
            r"UC Berkeley Mechanical Engineering undergraduate applicants\. "
            r"Deadline: (DATE)",
            text,
        )
        if (
            not cycle
            or not limit
            or "https://grad.berkeley.edu/admissions/" not in links
            or "Online Application for graduate admissions" not in text
        ):
            return False
        start = _division_opening(read)
        if not start or start[1] != cycle[1]:
            return False
        year = cycle[1]
        opening, closing = _parse_date(start[2]), _parse_date(limit[1])
        evidence = f"{start[0]} ({GRAD_REQUIREMENTS}). {limit[0]} … {cycle[0]}"
    else:
        url = STATS_URL
        text, _ = read(url)
        category = "berkeley-masds-eligible-undergraduates"
        cycle = _one_match(
            r"Applications for Fall (20\d{2}) open ([A-Za-z]+)\. (\d{1,2}, 20\d{2})",
            text,
        )
        limit = _one_match(
            r"Applicants must graduate from their undergraduate degree in Fall (20\d{2})"
            r" *, Spring (20\d{2}) or Summer \2 to be eligible to start in Fall \2",
            text,
        )
        dates = _one_match(
            r"F(\d{2}) Applications Open *: (\d{1,2}/\d{1,2}/20\d{2})\W+"
            r"F\1 Application Deadline *: (\d{1,2}/\d{1,2}/20\d{2})",
            text,
        )
        restriction = "For UC Berkeley Undergraduates Only."
        if (
            not cycle
            or not limit
            or not dates
            or restriction not in text
            or "5th-Year MA Statistics & Data Science" not in text
            or cycle[1] != limit[2]
            or cycle[1][-2:] != dates[1]
        ):
            return False
        year = cycle[1]
        opening, closing = _parse_date(dates[2]), _parse_date(dates[3])
        month = "September" if cycle[2] == "Sept" else cycle[2]
        if (
            not opening
            or str(opening.year) != limit[1]
            or opening != _parse_date(f"{month} {cycle[3]}")
        ):
            return False
        evidence = f"{cycle[0]} … {dates[0]} … {restriction} … {limit[0]}"
    _set_exact(
        programme,
        year,
        opening,
        closing,
        url,
        "Application deadline",
        f"{evidence} ({url}).",
    )
    if not window.opens_at:
        return False
    window.applicant_categories = [category]
    programme.admission_route = "restricted-master"
    return True


def enrich_mph(programme: DiscoveredProgramme, slug: str, read) -> bool:
    """The supplemental round has neither its own opening nor guaranteed review."""
    if slug not in _MPH_ROUTES or len(programme.windows) != 1:
        return False
    term, degree = _MPH_ROUTES[slug]
    window = programme.windows[0]
    if window.intake != f"{term} admission" or window.opens_at is not None:
        return False
    text, _ = read(MPH_URL)
    cycles = re.findall(
        r"Summer/Fall (20\d{2}) on-campus application cycle are below\. "
        r"For the on-campus graduate program, 11-month applicants are admitted for the summer term only\. "
        r"For all other on-campus programs, students are admitted for the fall term only\.",
        text,
    )
    if len(cycles) != 1 or text.count("Secondary Deadline:") != 1:
        return False
    year = cycles[0]
    end = re.search(
        rf"Secondary Deadline: (([A-Za-z]+ \d{{1,2}}), {year}) at \d{{1,2}}:\d{{2}}pm PST "
        r"\(for select programs only\) In the event that the following programs are "
        r"not full\*, applications will be accepted until \2: (.{1,400}?) "
        r"If your program/degree of interest is not listed above, it is not eligible for "
        r"the secondary deadline\. \*Applying for the second round does not guarantee "
        r"that your application will be reviewed\.",
        text,
    )
    if not end or degree not in end[3]:
        return False
    try:
        deadline = datetime.strptime(end[1], "%B %d, %Y").date()
    except ValueError:
        return False
    if deadline.isoformat() != window.closes_at:
        return False
    window.intake = f"{term} {year}"
    window.round = "Supplemental deadline (space available)"
    window.source_url = MPH_URL
    programme.application_url = MPH_URL
    programme.deadline_text = (
        f"Summer/Fall {year} on-campus application cycle … {end[0]}"
    )
    return True
