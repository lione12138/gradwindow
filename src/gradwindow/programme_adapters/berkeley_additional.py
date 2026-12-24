"""Programme-specific summer admissions for Biotechnology and MaCSS."""

from __future__ import annotations

from .base import DiscoveredProgramme
from .berkeley_dates import (
    GRAD_APPLY,
    GRAD_REQUIREMENTS,
    _division_opening,
    _one_match,
    _parse_date,
)

MBT_SITE = "https://mcb.berkeley.edu/masters"
MACSS_SITE = "https://macss.berkeley.edu/"
MACSS_APPLY = MACSS_SITE + "apply/?tab=admissions"
MACSS_INFO = "https://gradapp.berkeley.edu/register/informationsession_rsvp"
DASHBOARD = "https://graddashboard.berkeley.edu/"
ADDITIONAL_URLS = (MBT_SITE, MACSS_SITE, MACSS_APPLY, MACSS_INFO, DASHBOARD)

_MBT = "master-of-biotechnology"
_MACSS = "master-of-computational-social-science-macss"


def enrich_additional(programme: DiscoveredProgramme, slug: str, read) -> bool:
    if slug not in {_MBT, _MACSS} or len(programme.windows) != 1:
        return False
    window = programme.windows[0]
    if (
        window.intake != "Summer admission"
        or window.opens_at is not None
        or window.applicant_categories != ["all"]
        or programme.source_url != f"https://grad.berkeley.edu/program/{slug}/"
    ):
        return False

    portal = _one_match(
        r"Under Application Type, select the (20\d{2})-(20\d{2}) admissions cycle, "
        r"then choose the appropriate term: Summer and Fall Admissions or Spring \2 Admissions",
        read(GRAD_APPLY)[0],
    )
    if not portal or int(portal[1]) + 1 != int(portal[2]):
        return False
    year = int(portal[1])
    cohort = f"{year}-{portal[2][-2:]}"
    schedule = (
        _biotechnology(read, cohort) if slug == _MBT else _macss(read, year, cohort)
    )
    if not schedule:
        return False
    opening, closing, url, evidence = schedule
    if (
        not opening
        or not closing
        or opening.year != year - 1
        or closing.year != year
        or closing.isoformat() != window.closes_at
    ):
        return False
    window.intake = f"Summer {year}"
    window.opens_at = opening.isoformat()
    window.opens_at_basis = "official"
    window.source_url = url
    programme.application_url = GRAD_APPLY
    programme.deadline_text = f"{evidence} … {portal[0]} ({GRAD_APPLY})"
    programme.parse_status = "parsed"
    return True


def _biotechnology(read, cohort):

    text, links = read(MBT_SITE)
    cycle = _one_match(
        r"(DATE): Applications for our (20\d{2}-\d{2}) cohort are now open!", text
    )
    dates = _one_match(r"Applications open: (DATE) Applications close: (DATE)", text)
    term = "Our program admits for the summer term, so you will need to select Summer for the admit term."
    if (
        not cycle
        or not dates
        or cycle[2] != cohort
        or cycle[1] != dates[1]
        or "Master of Biotechnology" not in text
        or term not in text
        or GRAD_APPLY not in links
    ):
        return None
    evidence = f"{cycle[0]} … {dates[0]} … {term} ({MBT_SITE})"
    return _parse_date(dates[1]), _parse_date(dates[2]), MBT_SITE, evidence


def _macss(read, year, cohort):

    # Verify the department links to this public information-session notice.
    # It gives both the current deadline and the following year's deadline.
    text, links = read(MACSS_APPLY)
    if (
        "Apply MACSS" not in text
        or "https://grad.berkeley.edu/admissions/steps-to-apply/apply/" not in links
        or MACSS_INFO not in read(MACSS_SITE)[1]
    ):
        return None
    intake = _one_match(
        r"Are you planning to apply for the MaCSS (DATE) admissions deadline\? "
        r"Note: Those who are admitted in the upcoming admissions process will begin "
        r"classes on (DATE)\.",
        read(MACSS_INFO)[0],
    )
    start = _division_opening(read)
    if not intake or not start or int(start[1]) != year:
        return None
    opening, closing, classes = map(_parse_date, (start[2], intake[1], intake[2]))
    if (
        not opening
        or not closing
        or not classes
        or classes.year != year
        or classes <= closing
    ):
        return None
    # Fall wording alone is insufficient for Summer. Require a matching
    # application-wide launch for the same cycle, including its weekday.
    notice = _one_match(
        rf"The Graduate Application for the {cohort} admissions cycle will go live on "
        r"([A-Za-z]+, [A-Za-z]+ \d{1,2})\.",
        read(DASHBOARD)[0],
    )
    if not notice or notice[1] != f"{opening:%A, %B} {opening.day}":
        return None
    evidence = (
        f"{intake[0]} ({MACSS_INFO}) … {notice[0]} ({DASHBOARD}) … "
        f"{start[0]} ({GRAD_REQUIREMENTS})"
    )
    return opening, closing, MACSS_INFO, evidence
