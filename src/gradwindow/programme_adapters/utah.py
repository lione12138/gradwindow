from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import (
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .official_catalog import CatalogEntry, OfficialCatalogAdapter, normalise

CATALOG_URL = "https://gradschool.utah.edu/degree-programs-and-contacts/"
DIRECTORY_DATA_URL = f"{CATALOG_URL}directory_code.php"
APPLICATION_URL = "https://gradschool.utah.edu/future-students/admissions.php"
KAHLERT_APPLICATION_URL = (
    "https://www.cs.utah.edu/graduate/prospective-students/admissions/"
    "graduate-application/"
)
KAHLERT_DEADLINE_URL = (
    "https://www.cs.utah.edu/graduate/prospective-students/admissions/"
    "graduate-deadline-details/"
)
KAHLERT_PROGRAMMES = {"Computer Science MS", "Computing MS"}
MSW_DEADLINE_URL = "https://www.socwk.utah.edu/msw/program-deadlines.php"
MSW_APPLICATION_URL = "https://www.socwk.utah.edu/msw/apply/index.php"
_MSW_OPTIONS = {
    "advanced-standing-slc": "Advanced Standing MSW",
    "advanced-standing-online": "Advanced Standing MSW Online",
    "two-year": "2-Year Full-Time MSW",
    "two-year-online": "2-Year Full-Time MSW Online",
    "child-welfare-distance": "3-Year Child Welfare Title IV-E Distance",
    "child-welfare-online": "3-Year Child Welfare Title IV-E Online",
    "three-year-online": "3-Year MSW Online Program",
    "child-welfare-slc": "3-Year Title IV-E Salt Lake City Evening",
}
ECCLES = {
    f"{name} MS": f"https://eccles.utah.edu/programs/master-of-science-in-{name.lower().replace(' ', '-')}/admissions/"
    for name in (
        "Business Analytics",
        "Finance",
        "Cybersecurity Management",
        "Information Systems",
    )
}


class UtahAdapter(OfficialCatalogAdapter):
    university_id = "university-of-utah"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    school_prefix = "utah"
    institution_name = "University of Utah"
    minimum_expected_programmes = 122
    window_watch_urls = (KAHLERT_DEADLINE_URL, MSW_DEADLINE_URL, *ECCLES.values())
    retrieval_method = "official-graduate-degree-directory"
    catalogue_limitation_reason = (
        "Utah's Graduate School directory identifies master's degrees and their "
        "official departmental pages. Each graduate programme sets its own "
        "requirements and deadlines, so no central exact window is inferred."
    )

    def __init__(self, minimum_expected_programmes: int = 122) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(DIRECTORY_DATA_URL))
        guidance = normalise(
            BeautifulSoup(fetcher(APPLICATION_URL), "html.parser").get_text(
                " ", strip=True
            )
        ).casefold()
        if (
            "each graduate program sets its own application deadlines" not in guidance
            or "online application system" not in guidance
        ):
            raise ValueError("Utah's official graduate admission guide is missing")
        kahlert = [p for p in catalog.programmes if p.name in KAHLERT_PROGRAMMES]
        if {p.name for p in kahlert} != KAHLERT_PROGRAMMES:
            raise ValueError("Utah directory is missing a Kahlert master's programme")
        try:
            windows = _kahlert_windows(fetcher(KAHLERT_DEADLINE_URL))
        except (ValueError, FetchFailure) as exc:
            _defer(catalog, kahlert, KAHLERT_DEADLINE_URL, exc)
        else:
            for programme in kahlert:
                programme.application_url = KAHLERT_APPLICATION_URL
                programme.windows = list(windows)
                programme.parse_status = "incomplete"
                programme.deadline_text = (
                    "Kahlert publishes fall closing dates without an exact opening day."
                )
        for programme in catalog.programmes:
            if programme.name == "Social Work MSW":
                source = MSW_DEADLINE_URL
                try:
                    programme.windows = _msw_windows(fetcher(source))
                except (ValueError, FetchFailure) as exc:
                    _defer(catalog, [programme], source, exc)
                    continue
                programme.application_url = MSW_APPLICATION_URL
                programme.parse_status = "parsed"
                programme.deadline_text = (
                    "MSW deadlines apply separately to each listed option. Only one option may be selected per year. "
                    "Check eligibility for Advanced Standing and Child Welfare Title IV-E routes before applying."
                )
            elif programme.name in ECCLES:
                source = ECCLES[programme.name]
                try:
                    programme.windows = _eccles_windows(
                        fetcher(source), source, programme.name
                    )
                except (ValueError, FetchFailure) as exc:
                    _defer(catalog, [programme], source, exc)
                    continue
                programme.application_url = source
                programme.parse_status = "incomplete"
                programme.deadline_text = (
                    "Eccles lists priority and international deadlines without an opening day. "
                    "Check the programme page for scholarship and final deadline conditions."
                )
        return catalog

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for card in soup.select(".c-grid-layout__cell"):
            heading = card.select_one("h3")
            degree_node = card.select_one("p.h6")
            if heading is None or degree_node is None:
                continue
            degree = normalise(degree_node.get_text(" ", strip=True))
            if "master" not in degree.casefold():
                continue
            link = heading.select_one("a[href]")
            if link is not None:
                name = normalise(link.get_text(" ", strip=True))
            else:
                for decoration in heading.select('[aria-hidden="true"], .sr-only'):
                    decoration.decompose()
                name = normalise(heading.get_text(" ", strip=True))
            rows.append(
                CatalogEntry(
                    name=name,
                    degree_type=degree,
                    source_url=(
                        urljoin(CATALOG_URL, str(link["href"]))
                        if link is not None
                        else CATALOG_URL
                    ),
                )
            )
        return rows


def _defer(
    catalog: DiscoveredCatalog,
    programmes: list[DiscoveredProgramme],
    url: str,
    error: Exception,
) -> None:
    # Keep the last observations for these IDs without losing the rest of the directory.
    failed = catalog.diagnostics.setdefault("detailFailedProgrammeIds", [])
    for programme in programmes:
        programme.parse_status = "needs-review"
        programme.deadline_text = (
            "Departmental application dates need fresh verification."
        )
        failed.append(programme.id)
    catalog.warnings.append(
        {
            "reason": "DEPARTMENT_DEADLINE_UNAVAILABLE",
            "sourceUrl": url,
            "message": str(error)[:180],
        }
    )


def _date(value: str) -> str:
    return datetime.strptime(value, "%B %d, %Y").date().isoformat()


def _kahlert_windows(html: str) -> list[DiscoveredWindow]:
    text = normalise(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    # The same notice can announce the current deadline and next fall's
    # month-only opening. Bind each deadline to its own sentence.
    dates = {}
    for match in re.finditer(
        r"(?:The deadline for Fall (20\d{2}) applications is |"
        r"Applications? for Fall (20\d{2}) (?:will have to|must) be submitted between [a-z]+ and )"
        r"([a-z]+ \d{1,2},? 20\d{2})\b",
        text,
        re.I,
    ):
        year = match[1] or match[2]
        closes = _date(re.sub(r"(\d),? (20\d{2})$", r"\1, \2", match[3]))
        if int(closes[:4]) != int(year) - 1 or dates.setdefault(year, closes) != closes:
            raise ValueError("Conflicting Kahlert application dates")
    if not dates:
        raise ValueError("Kahlert fall application deadline not found")
    return [
        DiscoveredWindow(
            round="Fall admissions deadline",
            closes_at=closes,
            intake=f"Fall {year}",
            source_url=KAHLERT_DEADLINE_URL,
            opens_at_basis="missing",
        )
        for year, closes in sorted(dates.items())
    ]


def _msw_windows(html: str) -> list[DiscoveredWindow]:
    soup = BeautifulSoup(html, "html.parser")
    header = [
        "Program Option",
        "Program Location",
        "Program Length",
        "Application Opens",
        "Application Deadline",
        "Admission Decision Date*",
        "Deadline to Accept Offer of Admission",
        "Program Start Date",
    ]
    if (
        not soup.find("h1")
        or normalise(soup.h1.get_text(" ", strip=True)) != "MSW Program Deadlines"
    ):
        raise ValueError("Utah MSW schedule missing")
    tables = [
        t
        for t in soup.select("table")
        if t.find("tr")
        and [
            normalise(c.get_text(" ", strip=True)) for c in t.tr.find_all(["td", "th"])
        ]
        == header
    ]
    if len(tables) != 1:
        raise ValueError("Utah MSW application columns changed")
    remaining = _MSW_OPTIONS.copy()
    windows = []
    for row in tables[0].find_all("tr")[1:]:
        cells = row.find_all("td")
        if len(cells) != 8 or not (link := cells[0].find("a", href=True)):
            raise ValueError("Malformed Utah MSW option")
        name = normalise(link.get_text(" ", strip=True))
        href = urljoin(MSW_DEADLINE_URL, str(link["href"]))
        route = re.fullmatch(
            r"https://www\.socwk\.utah\.edu/msw/programs/([a-z-]+)\.php", href
        )
        if not route or remaining.pop(route[1], None) != name:
            raise ValueError("Unknown Utah MSW option")
        values = [normalise(c.get_text(" ", strip=True)) for c in cells]
        opens, closes = map(_date, values[3:5])
        start = re.fullmatch(r"(Summer|Fall) (20\d{2}) \((May|August)\)", values[7])
        if not start or (start[1], start[3]) not in {
            ("Summer", "May"),
            ("Fall", "August"),
        }:
            raise ValueError("Unknown Utah MSW start term")
        # Preserve the faculty's explicit May/August starts rather than the
        # directory-wide June/September defaults used for term-only labels.
        term = values[7]
        start_month = f"{start[2]}-{'05' if start[1] == 'Summer' else '08'}"
        if int(start[2]) != int(opens[:4]) + 1 or not opens < closes < start_month:
            raise ValueError("Invalid Utah MSW application period")
        windows.append(
            DiscoveredWindow(
                round=name,
                intake=term,
                opens_at=opens,
                closes_at=closes,
                source_url=MSW_DEADLINE_URL,
                opens_at_basis="official",
            )
        )
    if remaining:
        raise ValueError("Missing Utah MSW application periods")
    return windows


def _eccles_windows(html: str, url: str, name: str) -> list[DiscoveredWindow]:
    page = BeautifulSoup(html, "html.parser")
    title = f"Master of Science in {name.removesuffix(' MS')}"
    if not page.title or title not in normalise(page.title.get_text(" ", strip=True)):
        raise ValueError("Unexpected Utah business programme")
    windows = []
    terms = set()
    for table in page.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        term = re.fullmatch(
            r"((?:Fall|Spring|Summer) (20\d{2})) Entry",
            normalise(rows[0].get_text(" ", strip=True)),
        )
        if not term:
            continue
        data = [
            [normalise(c.get_text(" ", strip=True)) for c in row.find_all("td")]
            for row in rows[1:]
        ]
        if (
            term[1] in terms
            or any(len(row) != 2 for row in data)
            or [row[0] for row in data]
            != [
                "Priority Deadline",
                "International Deadline",
                "Scholarship Deadline",
                "Final Deadline",
            ]
        ):
            raise ValueError("Unexpected Eccles application table")
        terms.add(term[1])
        # The general final deadline does not label an eligible category.
        # Do not present it as an extension of the international deadline.
        priority, international, _, final = [_date(row[1]) for row in data]
        expected_year = int(term[2]) - (term[1].startswith("Spring"))
        if not priority <= international <= final or any(
            int(d[:4]) != expected_year for d in (priority, international, final)
        ):
            raise ValueError("Eccles intake and deadlines disagree")
        for label, closes, category in [
            ("Priority Deadline", priority, "all"),
            ("International Deadline", international, "international-students"),
        ]:
            windows.append(
                DiscoveredWindow(
                    round=label,
                    intake=term[1],
                    closes_at=closes,
                    source_url=url,
                    applicant_categories=[category],
                    opens_at_basis="missing",
                )
            )
    if not windows:
        raise ValueError("Missing Eccles application dates")
    return windows
