from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = "https://www.unil.ch/unil/fr/home/menuinst/etudier/masters.html"
APPLICATION_URL = "https://candidature.unil.ch/"
_SEMESTER = re.compile(
    r"Semestre (de printemps|d['’]automne) (20\d{2})(?:\s*/\s*20\d{2})?",
    re.IGNORECASE,
)
_PORTAL_CLOSED = "Les inscriptions sont actuellement fermées."
_MONTHS = {
    "janvier": 1,
    "février": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "août": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "décembre": 12,
}


class LausanneAdapter:
    university_id = "university-of-lausanne"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, APPLICATION_URL)
    retrieval_method = "official-master-catalogue-and-application-portal"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "lausanne-master-admissions"

    def __init__(self, minimum_expected_programmes: int = 40) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        programmes = _programmes(fetcher(CATALOG_URL))
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                f"Lausanne catalogue contained {len(programmes)} master's "
                f"programmes; expected at least {self.minimum_expected_programmes}"
            )
        portal = BeautifulSoup(fetcher(APPLICATION_URL), "html.parser")
        closed = any(
            normalise(value).startswith(_PORTAL_CLOSED)
            for value in portal.stripped_strings
        )
        windows = []
        warnings = []
        diagnostics = {}
        if closed:
            deadline_text = (
                "UNIL's official application portal reports that applications "
                "are closed and does not show exact dates for the next intake."
            )
            warnings.append(
                {
                    "reason": "APPLICATION_PORTAL_CLOSED",
                    "message": deadline_text,
                    "sourceUrl": APPLICATION_URL,
                }
            )
            diagnostics["detailUnvisitedProgrammeIds"] = [
                self.known_programme_window_scope_id
            ]
        else:
            windows = _application_windows(portal)
            deadline_text = (
                "UNIL's official application portal publishes exact closing dates. "
                "The opening date is unavailable, so the closing dates remain guidance."
            )

        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="Master admissions",
                degree_type="Master",
                faculty="University of Lausanne",
                department="Admissions Office",
                source_url=APPLICATION_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=deadline_text,
                parse_status="no-deadline" if closed else "incomplete",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=programmes,
            diagnostics=diagnostics,
            warnings=warnings,
        )


def _programmes(html: str) -> list[DiscoveredProgramme]:
    programmes: dict[str, DiscoveredProgramme] = {}
    soup = BeautifulSoup(html, "html.parser")
    for accordion in soup.select(".accordion-question"):
        faculty_node = accordion.select_one(".accordion-btn-text")
        faculty = normalise(
            faculty_node.get_text(" ", strip=True)
            if faculty_node is not None
            else "University of Lausanne"
        )
        for link in accordion.select(".accordion-text a[href*='/masters/']"):
            name = normalise(link.get_text(" ", strip=True))
            source_url = urljoin(CATALOG_URL, str(link.get("href", "")).strip())
            if not name or not source_url:
                continue
            programme_id = f"lausanne-{slug(source_url.rsplit('/', 1)[-1])}-master"
            programmes.setdefault(
                programme_id,
                DiscoveredProgramme(
                    id=programme_id,
                    name=name,
                    degree_type="Master",
                    faculty=faculty,
                    department=faculty,
                    source_url=source_url,
                    application_url=APPLICATION_URL,
                    windows=[],
                    deadline_text=(
                        "Programme is listed in UNIL's official master catalogue. "
                        "Consult the official application portal for dates."
                    ),
                    parse_status="no-deadline",
                    retrieval_method=(
                        "official-master-catalogue-and-application-portal"
                    ),
                    evidence_quality="official-full-text",
                ),
            )
    return sorted(programmes.values(), key=lambda item: item.name.casefold())


def _application_windows(soup: BeautifulSoup) -> list[DiscoveredWindow]:
    terms = {
        match.groups()
        for value in soup.stripped_strings
        if (match := _SEMESTER.fullmatch(normalise(value))) is not None
    }
    if len(terms) != 1:
        raise ValueError("UNIL portal did not expose a single current semester intake")
    season, raw_year = terms.pop()
    intake_year = int(raw_year)
    spring = season.casefold() == "de printemps"
    intake = f"{'Spring' if spring else 'Fall'} {intake_year}"
    deadline_year = intake_year - 1 if spring else intake_year

    for row in soup.select("table tr"):
        cells = row.select("td")
        if len(cells) != 2 or normalise(cells[0].get_text(" ", strip=True)) != "Master":
            continue
        deadline_text = normalise(cells[1].get_text(" ", strip=True))
        dates = re.findall(
            r"(\d{1,2})\s+([A-Za-zÀ-ÿ]+)(?:\s+(20\d{2}))?",
            deadline_text,
            re.IGNORECASE,
        )
        if len(dates) < 2:
            continue
        return [
            DiscoveredWindow(
                round=label,
                applicant_categories=[category],
                closes_at=_french_date(value, deadline_year),
                intake=intake,
                source_url=APPLICATION_URL,
                opens_at_basis="missing",
            )
            for value, label, category in (
                (dates[0], "General application deadline", "all"),
                (dates[1], "Study-visa application deadline", "international-students"),
            )
        ]
    raise ValueError("UNIL portal did not expose master closing dates")


def _french_date(value: tuple[str, str, str], year: int) -> str:
    day, raw_month, explicit_year = value
    month = _MONTHS.get(raw_month.casefold())
    if month is None:
        raise ValueError(f"Unsupported UNIL month: {raw_month}")
    return (
        datetime(int(explicit_year) if explicit_year else year, month, int(day))
        .date()
        .isoformat()
    )
