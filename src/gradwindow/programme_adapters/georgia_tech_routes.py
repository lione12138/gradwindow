"""Qualify dated Atlanta portal entries using school admissions instructions."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise

_ANALYTICS = "https://www.analytics.gatech.edu/admissions"
_INTA = "https://inta.gatech.edu/graduate/admissions"
_ALIS = "https://modlangs.gatech.edu/graduate/ms-alis"
_GIST = "https://planning.gatech.edu/master-science-geographic-information-science-technology"
_ECON = "https://econ.gatech.edu/ms-economics"
_STUTTGART = "https://www.me.gatech.edu/graduate-program"
_BUILDING = "https://bc.gatech.edu/master-science-building-construction-and-facility-management/"
_ESTATE = "https://bc.gatech.edu/master-real-estate-development"

# Only these exact Atlanta programme names use these instructions. In particular
# Global Development also has a separate City and Regional Planning route.
_ROUTES = {
    "Applied Languages & Intercultural Studies": _ALIS,
    "Geographic Information Science & Technology": _GIST,
    "Analytics (Analytical Tools) - On Campus": _ANALYTICS,
    "Analytics (Business Analytics) - On Campus": _ANALYTICS,
    "Analytics (Computational Data Analytics) - On Campus": _ANALYTICS,
    "Mechanical Engineering (Joint program with Stuttgart)": _STUTTGART,
    "Economics": _ECON,
    "Global Development (International Affairs)": _INTA,
    "International Affairs": _INTA,
    "International Affairs, Science & Technology": _INTA,
    "International Security": _INTA,
    "Building Construction & Facilities Management": _BUILDING,
    "Real Estate Development": _ESTATE,
}
ROUTE_URLS = tuple(dict.fromkeys(_ROUTES.values()))
_DAY = r"[A-Za-z]+\.? \d{1,2}(?:st|nd|rd|th)?"
_ROLLING = "Rolling deadline (space available)"


def _matches_closing(text: str, prefix: str, closing: date) -> bool:
    # Annual policies can label a *dated* portal observation, never supply its year.
    day = rf"(?:{closing:%B}|{closing:%b}\.?) 0?{closing.day}(?:st|nd|rd|th)?\b"
    expected = rf"{day}(?:,? {closing.year})?(?!,? \d{{4}})"
    return len(re.findall(prefix, text)) == 1 and bool(
        re.search(prefix + expected, text)
    )


def _analytics_rounds(
    window: DiscoveredWindow, text: str, closing: date
) -> list[DiscoveredWindow]:
    # “Available by” is not a precise date of opening.
    intake = window.intake
    priority = re.findall(
        rf"The Priority Application Deadline for the {intake} MS in Analytics Atlanta cohort is ({_DAY})\s*\.",
        text,
    )
    if (
        f"Deadlines for {intake}" not in text
        or len(priority) != 1
        or "The application deadlines are the same for both domestic and international applicants."
        not in text
        or not _matches_closing(text, "The Late Deadline is ", closing)
    ):
        return []
    label = re.sub(r"(?<=\d)(?:st|nd|rd|th)$", "", priority[0])
    try:
        early = datetime.strptime(f"{label} {closing.year}", "%B %d %Y").date()
    except ValueError:
        return []
    if early >= closing:
        return []
    return [
        replace(
            window,
            round="Priority deadline",
            closes_at=early.isoformat(),
            source_url=_ANALYTICS,
        ),
        replace(window, round="Late deadline"),
    ]


def _qualify(window: DiscoveredWindow, url: str, text: str) -> list[DiscoveredWindow]:
    term = re.fullmatch(r"(Fall|Spring) (20\d\d)", window.intake or "")
    if (
        not term
        or window.round != "Application deadline"
        or window.opens_at
        or window.applicant_categories != ["all"]
    ):
        return []
    season, year = term.groups()
    closing = date.fromisoformat(window.closes_at)
    application_year = int(year) - 1 if season == "Spring" else int(year)
    if closing.year != application_year:
        return []
    if season != "Fall" and url not in {_STUTTGART, _BUILDING, _ESTATE}:
        return []
    if url == _ANALYTICS:
        return _analytics_rounds(window, text, closing)
    if url == _ALIS:
        if "Applied Languages and Intercultural Studies" in text and _matches_closing(
            text, r"Regular Deadline\s*:\s*", closing
        ):
            return [replace(window, round="Regular deadline")]
    elif url == _GIST:
        if "Geographic Information Science & Technology" in text and _matches_closing(
            text,
            "All other applications can be submitted by the regular application deadline of ",
            closing,
        ):
            return [replace(window, round="Regular deadline")]
    elif url == _STUTTGART:
        if "Joint M.S. with Universität Stuttgart (For Domestic Students Only)" in text:
            return [replace(window, applicant_categories=["domestic-students"])]
    elif url in {_BUILDING, _ESTATE}:
        degree = (
            "Master of Science in Building Construction and Facility Management"
            if url == _BUILDING
            else "Master of Real Estate Development"
        )
        prefix = (
            rf"{season} Admission: Early Deadline on {_DAY} "
            rf"Late Deadline for International applicants on {_DAY} "
            r"Late Deadline for U\.S\. Applicants on "
        )
        if degree in text and _matches_closing(text, prefix, closing):
            return [
                replace(
                    window,
                    round="Late deadline",
                    applicant_categories=["domestic-students"],
                )
            ]
    elif url in {_ECON, _INTA}:
        # INTA reserves rolling submissions for domestic applicants only.
        if url == _INTA:
            prefix = rf"International students also must apply by (?P<cutoff>{_DAY})\. Applications received after (?P=cutoff) "
            if (
                "Sam Nunn School of International Affairs" not in text
                or "Master's programs" not in text
            ):
                return []
        else:
            prefix = rf"priority admissions deadline for the M\.S\. in Economics is {_DAY}\. All applications received after this date "
        if _matches_closing(
            text,
            prefix
            + "will be considered on a rolling and space-available admissions basis through ",
            closing,
        ):
            return [
                replace(
                    window,
                    round=_ROLLING,
                    applicant_categories=["domestic-students"]
                    if url == _INTA
                    else ["all"],
                )
            ]
    return []


def _apply(programme: DiscoveredProgramme, url: str, text: str, today: date) -> bool:
    # The portal can add the next cycle before the current one has closed.
    # Recheck every live term and leave expired observations untouched.
    seasons = (
        ("Fall", "Spring") if url in {_STUTTGART, _BUILDING, _ESTATE} else ("Fall",)
    )
    checked = set()
    windows = []
    for window in programme.windows:
        term = re.fullmatch(r"(Fall|Spring) 20\d\d", window.intake or "")
        if not term or term[1] not in seasons or window.closes_at < today.isoformat():
            windows.append(window)
            continue
        if window.intake in checked:
            return False
        checked.add(window.intake)
        resolved = _qualify(window, url, text)
        if not resolved:
            # Do not replace an earlier reviewed scope with an unqualified
            # second term merely because one of this programme's terms matched.
            return False
        windows.extend(resolved)
    if not checked:
        return False
    programme.windows = windows
    programme.deadline_text += f" Round and applicant instructions: {url}"
    return True


def enrich_routes(
    catalog: DiscoveredCatalog, fetcher: Fetcher, *, today: date | None = None
) -> None:
    today = today or date.today()
    pages: dict[str, str] = {}
    for programme in catalog.programmes:
        url = _ROUTES.get(programme.name)
        if not url or not programme.id.endswith("-atlanta-master"):
            continue
        if url not in pages:
            try:
                html = fetcher(url)
            except Exception as exc:
                catalog.warnings.append(
                    {
                        "sourceUrl": url,
                        "reason": f"Programme instructions unavailable: {type(exc).__name__}",
                    }
                )
                pages[url] = ""
            else:
                pages[url] = normalise(
                    BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
                )
        if not _apply(programme, url, pages[url], today):
            if pages[url]:
                catalog.warnings.append(
                    {
                        "sourceUrl": url,
                        "reason": f"No unambiguous portal deadline match for {programme.id}.",
                    }
                )
            catalog.diagnostics.setdefault("detailFailedProgrammeIds", []).append(
                programme.id
            )
