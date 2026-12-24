"""Evidence checks shared by Berkeley Graduate Division routes."""

from __future__ import annotations

import re
from datetime import datetime

_FULL_DATE_FORMAT = "%B %d, %Y"

GRAD_REQUIREMENTS = (
    "https://grad.berkeley.edu/admissions/application-process/requirements/"
)
GRAD_APPLY = "https://gradapp.berkeley.edu/apply/"


def _one_match(pattern, text):
    matches = list(
        re.finditer(pattern.replace("DATE", r"[A-Za-z]+ \d{1,2}, 20\d{2}"), text, re.I)
    )
    return matches[0] if len(matches) == 1 else None


def _parse_date(value):
    try:
        return datetime.strptime(
            value, "%m/%d/%Y" if "/" in value else _FULL_DATE_FORMAT
        ).date()
    except ValueError:
        return None


def _division_opening(read):
    return _one_match(
        r"For Fall (20\d{2}) admissions, the application will open on (DATE) at "
        r"\d{1,2}:\d{2} [ap]m Pacific Time",
        read(GRAD_REQUIREMENTS)[0],
    )


def _set_exact(programme, year, opening, closing, url, label, evidence):
    window = programme.windows[0]
    if (
        not opening
        or not closing
        or closing.isoformat() != window.closes_at
        or closing.year != int(year)
        or opening.year != int(year) - 1
    ):
        return
    window.intake = f"Fall {year}"
    window.round = label
    window.opens_at = opening.isoformat()
    window.opens_at_basis = "official"
    window.source_url = url
    programme.application_url = GRAD_APPLY
    programme.deadline_text = evidence
    programme.parse_status = "parsed"
