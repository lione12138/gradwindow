from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .official_catalog import normalise, slug

CATALOG_URL = "https://graduate.as.virginia.edu/graduate-degree-programs"
DEADLINES_URL = "https://graduate.as.virginia.edu/deadlines"
APPLICATION_URL = "https://applycentral.virginia.edu/apply/"
_MASTER_BADGES = {"MA", "MS", "MFA"}
_DEADLINE_DATES = {
    "december 1": (12, 1),
    "december 15": (12, 15),
    "january 15": (1, 15),
    "march 1": (3, 1),
    "may 1": (5, 1),
}
_OPENING_POLICY = "application portal for all degree programs opens on October 1"
_CYCLE_RE = re.compile(
    r"\b(20\d{2})\s*[-–]\s*(20\d{2})\s+(?:application\s+)?cycle\b", re.I
)


class VirginiaAdapter(BaseProgrammeAdapter):
    university_id = "university-of-virginia"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, DEADLINES_URL)
    catalogue_limitation_reason = (
        "The official Graduate School of Arts & Sciences catalogue and deadline "
        "page cover its master's degrees, not every professional school at UVA. "
        "Paused programmes and deadline dates without an explicit application "
        "cycle remain in monitoring."
    )
    known_programme_window_scope_type = "programme"
    known_programme_window_scope_id = None

    def __init__(
        self,
        minimum_expected_programmes: int = 15,
        minimum_expected_deadlines: int = 15,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.minimum_expected_deadlines = minimum_expected_deadlines

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        deadlines_html = fetcher(DEADLINES_URL)
        cycle, deadlines = _deadlines(
            deadlines_html,
            minimum_expected_deadlines=self.minimum_expected_deadlines,
        )
        programmes = _programmes(fetcher(CATALOG_URL), cycle, deadlines)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                f"Virginia catalogue contained {len(programmes)} master's "
                f"programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(
            application_opens_at=date(cycle[0], 10, 1).isoformat() if cycle else None,
            programmes=programmes,
        )


def _programmes(
    html: str,
    cycle: tuple[int, int] | None,
    deadlines: dict[tuple[str, str], str | None],
) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    programmes = []
    for row in soup.select(".views-row"):
        link = row.select_one("a[href*='/graduate-degree-programs/']")
        if link is None:
            continue
        subject = normalise(link.get_text(" ", strip=True))
        source_url = urljoin(CATALOG_URL, str(link["href"]))
        badges = [
            normalise(node.get_text(" ", strip=True))
            for node in row.select(".dp-badge")
            if normalise(node.get_text(" ", strip=True)) in _MASTER_BADGES
        ]
        for degree in badges:
            name = f"{subject} {degree}"
            key = (_subject_key(subject), degree)
            deadline = deadlines.get(key)
            windows = []
            deadline_text = (
                "The official deadline page does not list this master's degree."
            )
            if deadline is not None:
                deadline_text = (
                    f"The Graduate School lists an October 1 opening and {deadline.title()} "
                    "closing date for this programme."
                )
                if cycle:
                    windows.append(_window(name, cycle, deadline))
                else:
                    deadline_text += (
                        " The deadline page does not identify the application cycle."
                    )
            elif key in deadlines:
                deadline_text = (
                    "The official deadline page marks applications as paused."
                )
            programmes.append(
                DiscoveredProgramme(
                    id=f"virginia-{slug(subject)}-{degree.casefold()}",
                    name=name,
                    degree_type=degree,
                    faculty="Graduate School of Arts & Sciences",
                    department=subject,
                    source_url=source_url,
                    application_url=APPLICATION_URL,
                    windows=windows,
                    deadline_text=deadline_text,
                    parse_status="parsed" if windows else "no-deadline",
                    retrieval_method="official-gsas-degree-and-deadline-pages",
                    evidence_quality="official-full-text",
                )
            )
    return sorted(programmes, key=lambda item: item.name.casefold())


def _deadlines(
    html: str, *, minimum_expected_deadlines: int
) -> tuple[tuple[int, int] | None, dict[tuple[str, str], str | None]]:
    soup = BeautifulSoup(html, "html.parser")
    page_paragraphs = (normalise(p.get_text(" ", strip=True)) for p in soup.select("p"))
    policy = next((text for text in page_paragraphs if _OPENING_POLICY in text), "")
    if not policy:
        raise ValueError("Virginia's official October 1 opening policy is missing")
    cycle = None
    if match := _CYCLE_RE.search(policy):
        opening_year, intake_year = int(match[1]), int(match[2])
        if intake_year != opening_year + 1:
            raise ValueError("Virginia's official application cycle is inconsistent")
        cycle = (opening_year, intake_year)
    elif "fall semester of the subsequent academic year" not in policy:
        raise ValueError("Virginia's official fall intake policy is missing")

    deadlines: dict[tuple[str, str], str | None] = {}
    degree = ""
    for heading in soup.select("h2, h3"):
        heading_text = normalise(heading.get_text(" ", strip=True))
        if heading.name == "h2":
            degree = {
                "Master of Art": "MA",
                "Master of Arts": "MA",
                "Master of Fine Arts": "MFA",
                "Master of Science": "MS",
            }.get(heading_text, "")
            continue
        if not degree:
            continue
        deadline = heading_text.casefold()
        if re.fullmatch(r"january 15\s*[-–]\s*may 1", deadline):
            deadline = "may 1"
        if deadline not in _DEADLINE_DATES:
            continue
        sibling = heading.find_next_sibling()
        paragraphs = []
        while sibling is not None and sibling.name not in {"h2", "h3"}:
            if sibling.name == "p":
                if text := normalise(sibling.get_text(" ", strip=True)):
                    paragraphs.append(text)
            sibling = sibling.find_next_sibling()
        subject_text = paragraphs[-1] if paragraphs else ""
        for subject in _subjects(subject_text):
            paused = (
                "applications paused" in subject.casefold()
                or "not accepting" in subject.casefold()
            )
            clean = normalise(re.sub(r"\s*\([^)]*\)", "", subject))
            if clean.startswith("Politics-"):
                clean = "Politics"
            if clean:
                deadlines[(_subject_key(clean), degree)] = None if paused else deadline
    if len(deadlines) < minimum_expected_deadlines:
        raise ValueError("Virginia's master's deadline table is incomplete")
    return cycle, deadlines


def _subjects(value: str) -> list[str]:
    prefixes = ("The following programs accept applications through May 1,",)
    if value.startswith(prefixes):
        return []
    return [normalise(item) for item in value.split(",") if normalise(item)]


def _subject_key(value: str) -> str:
    return normalise(value.replace("&", " and ")).casefold()


def _window(name: str, cycle: tuple[int, int], deadline: str) -> DiscoveredWindow:
    opening_year, intake_year = cycle
    month, day = _DEADLINE_DATES[deadline]
    return DiscoveredWindow(
        round=f"{name} application",
        opens_at=date(opening_year, 10, 1).isoformat(),
        closes_at=date(
            opening_year if month >= 10 else intake_year, month, day
        ).isoformat(),
        applicant_categories=["all"],
        intake=f"Fall {intake_year}",
        source_url=DEADLINES_URL,
        opens_at_basis="official",
    )
