from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from ..http_client import FetchedPage, FetchFailure, fetch_page
from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    InconsistentCatalogueError,
)

UNIVERSITY_ID = "delft-university-of-technology"
CATALOG_URL = "https://www.tudelft.nl/en/education/programmes/masters"
DATES_URL = (
    "https://www.tudelft.nl/en/education/admission-and-application/"
    "msc-international-diploma/dates-deadlines"
)
APPLICATION_URL = (
    "https://www.tudelft.nl/en/education/admission-and-application/"
    "msc-international-diploma/application-procedure"
)
_PROGRAMME_PATH = "/en/education/programmes/masters/"
_NON_DUTCH_ROUTE = "/admission-and-application/non-dutch-bsc-degree"
_FACULTY_ROUTES = {
    CATALOG_URL + "/aubs/msc-architecture-urbanism-and-building-sciences": (
        "international-diploma-eu-efta"
    ),
    CATALOG_URL + "/gm/msc-geomatics": "international-diploma",
}

# These official routes have used multiple headings for the same degree.
_CANONICAL_TITLES = {
    "agp/msc-applied-geophysics": "MSc Applied Geophysics",
    "gm/msc-geomatics": "MSc Geomatics for the Built Environment",
    "til/msc-transport-infrastructure-and-logistics": (
        "MSc Transport, Infrastructure and Logistics"
    ),
}

# Use the programme page for the current partner link and eligibility rules.
_SEPARATE_ROUTES = {
    "sgim": "Utrecht University handles GIMA applications.",
    "ie": "Leiden University handles Industrial Ecology applications.",
    "made": "Wageningen University & Research handles MADE applications.",
    "lo": "Check the Dutch-language teacher training route for Science Education.",
    "sec": "Check the renamed Dutch-language Science Education programme.",
}


@dataclass(frozen=True)
class _CalendarDate:
    estimated_date: str
    date_text: str
    excerpt: str


@dataclass(frozen=True)
class _Calendar:
    opening: _CalendarDate
    early: _CalendarDate
    main: _CalendarDate
    early_programmes: frozenset[str]


def is_tudelft_masters_page(url: str) -> bool:
    """Only the official public HTML routes, excluding other hosts and files."""
    return bool(
        re.fullmatch(
            r"https://www\.tudelft\.nl/en/education/"
            r"(?:programmes/masters|admission-and-application/msc-international-diploma)"
            r"(?:/[a-zA-Z0-9-]+)*/?",
            url,
        )
    )


def fetch_tudelft_html(url: str, fetcher: Callable[..., FetchedPage]) -> FetchedPage:
    # The public HTML pages can reject the default desktop browser headers.
    page = fetcher(
        url,
        user_agent="GradWindow/1.0 (+https://gradwindow.com)",
        timeout=30,
        max_bytes=1_500_000,
        accept="text/html,application/xhtml+xml",
    )
    if page.final_url.rstrip("/") != url.rstrip("/") or page.truncated:
        raise FetchFailure("TU Delft redirected or truncated the page", kind="blocked")
    return page


class TUDelftAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (
        DATES_URL,
        *_FACULTY_ROUTES,
        *(url + _NON_DUTCH_ROUTE for url in _FACULTY_ROUTES),
    )
    browser_wait_for_selectors = {
        CATALOG_URL: f'a[href*="{_PROGRAMME_PATH}"] .label-keywords',
        DATES_URL: "table tr td",
    }

    @staticmethod
    def direct_catalog_fetcher(url: str) -> str:
        page = fetch_tudelft_html(url, fetch_page)
        if url == CATALOG_URL and _PROGRAMME_PATH not in page.body:
            raise FetchFailure("TU Delft returned no programme links", kind="blocked")
        return page.body

    def __init__(
        self,
        minimum_expected_programmes: int = 30,
        intake_year: int | None = None,
    ) -> None:
        # The calendar does not state a year. Use this only to align observations.
        now = datetime.now(timezone.utc)
        self.intake_year = intake_year or now.year + (now.month >= 5)
        self.intake = f"{self.intake_year} (estimated cycle)"
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        date_rules = _parse_date_rules(fetcher(DATES_URL), self.intake_year)
        programmes = _parse_programmes(fetcher(self.catalog_url), date_rules)
        if len(programmes) < self.minimum_expected_programmes:
            raise InconsistentCatalogueError(
                f"TU Delft master catalogue only contained {len(programmes)} "
                f"programmes; expected at least {self.minimum_expected_programmes}",
                urls=[self.catalog_url],
            )
        catalog = DiscoveredCatalog(application_opens_at=None, programmes=programmes)
        for programme in programmes:
            category = _FACULTY_ROUTES.get(programme.source_url)
            if not category:
                continue
            source = programme.source_url + _NON_DUTCH_ROUTE
            try:
                course_html = fetcher(programme.source_url)
                route_html = fetcher(source)
            except Exception as exc:
                reason = f"Faculty dates unavailable: {type(exc).__name__}"
            else:
                if _faculty_window(
                    programme, category, source, date_rules, course_html, route_html
                ):
                    continue
                reason = "Faculty dates, intake or application route require review."
            catalog.warnings.append({"sourceUrl": source, "reason": reason})
            catalog.diagnostics.setdefault("detailFailedProgrammeIds", []).append(
                programme.id
            )
        return catalog


def _faculty_window(
    programme: DiscoveredProgramme,
    category: str,
    source: str,
    rules: _Calendar,
    course_html: str,
    route_html: str,
) -> bool:
    """Use only dated faculty evidence. Keep the January time conflict explicit."""
    matches = [w for w in programme.windows if w.applicant_categories == [category]]
    if len(matches) != 1:
        return False
    window = matches[0]
    course = BeautifulSoup(course_html, "html.parser")
    route = BeautifulSoup(route_html, "html.parser")

    def text(tag: Tag) -> str:
        return _normalise_text(tag.get_text(" ", strip=True)).replace(" .", ".")

    if [text(h) for h in course.select("h1")] != [programme.name] or [
        text(h) for h in route.select("h1")
    ] != ["Non-Dutch BSc degree"]:
        return False
    starts = [text(p) for p in course.select("p") if text(p).startswith("Start:")]
    eu = category == "international-diploma-eu-efta"
    if len(starts) != 1 or not (
        starts[0].endswith("New students can only enrol in September.")
        if eu
        else starts[0] == "Start: September"
    ):
        return False

    # Both the year and the dates must appear in this faculty's own procedure.
    headings = [
        h for h in route.select("h3") if text(h).startswith("Application procedure")
    ]
    if len(headings) != 1:
        return False
    heading = headings[0]
    year = date.fromisoformat(window.closes_at).year
    if text(heading) != f"Application procedure ({year}–{year + 2})":
        return False
    paragraphs = []
    labels = []
    for tag in heading.find_all_next(["h1", "h2", "h3", "h4", "dt", "p"]):
        if tag.name.startswith("h"):
            break
        if tag.name == "dt":
            labels.append(tag)
        else:
            paragraphs.append(tag)
    if eu:
        if [text(label) for label in labels] != [
            "Non-EU/EFTA nationals",
            "EU/EFTA nationals",
        ]:
            return False
        panel = labels[1].find_next_sibling()
        if not panel or panel.name != "dd":
            return False
        closing = text(panel)
    else:
        if labels or any("EU/EFTA" in text(p) for p in paragraphs):
            return False
        closing = " ".join(text(p) for p in paragraphs)

    deadline = f"Deadline is {rules.main.date_text} {year} (23:59 CEST)."
    opening = f"Our online application system will be available as from {rules.opening.date_text} {year - 1}."
    portal = [p for p in paragraphs if "online application system" in text(p)]
    if (
        not rules.main.excerpt.startswith(f"{rules.main.date_text} (23:59 CEST)")
        or not closing.startswith(deadline)
        or closing.count("Deadline is") != 1
        or sum(text(p).count("Deadline is") for p in paragraphs) != (2 if eu else 1)
        or len(portal) != 1
        or portal[0].find_parent("dd")
        or (eu and text(portal[0]) != opening)
        or text(portal[0]).count("online application system") != 1
        or not text(portal[0]).endswith(opening)
        or [
            urljoin(source, a["href"])
            for a in portal[0].select("a[href]")
            if text(a) == "online application system"
        ]
        != [APPLICATION_URL]
    ):
        return False

    scope = " EU/EFTA nationals." if eu else ""
    proof = f"Non-Dutch BSc degree. {text(heading)}.{scope}"
    window.intake = f"September {year}"
    window.opens_at_basis = "official"
    window.source_url = source
    window.opening_evidence = f"{proof} {opening}"
    window.closing_evidence = deadline
    window.deadline_evidence = DeadlineObservation(
        basis="exact",
        excerpt=f"{proof} {deadline}",
        date_text=f"{rules.main.date_text} {year}",
        source_url=source,
    )
    if eu and year == 2027:
        # Both sources establish the same day, but the two zone labels
        # disagree. Bind only this reviewed panel. Do not infer a clock.
        early_panel = labels[0].find_next_sibling()
        early_deadline = "Deadline is 15 January 2027 (23:59 CEST)."
        non_eu = [
            w
            for w in programme.windows
            if w.applicant_categories == ["international-diploma-non-eu-efta"]
        ]
        if (
            len(non_eu) == 1
            and early_panel
            and early_panel.name == "dd"
            and text(early_panel)
            == early_deadline
            + " The programme aims for a diverse and balanced student population, "
            "which will be considered in the admission process."
            and rules.early.excerpt.startswith("15 January (23:59 CET)")
            and non_eu[0].opens_at == "2026-10-15"
            and non_eu[0].closes_at == "2027-01-15"
        ):
            early = non_eu[0]
            early_proof = (
                f"Non-Dutch BSc degree. {text(heading)}. Non-EU/EFTA nationals."
            )
            early.intake = window.intake
            early.opens_at_basis = "official"
            early.source_url = source
            early.opening_evidence = f"{early_proof} {opening}"
            early.closing_evidence = (
                f"{early_deadline} University calendar: 15 January (23:59 CET). "
                f"Time zones disagree. Verify the cutoff before submission. {DATES_URL}"
            )
            early.deadline_evidence = DeadlineObservation(
                basis="exact",
                excerpt=f"{early_proof} {early_deadline}",
                date_text="15 January 2027",
                source_url=source,
            )
    if all(w.opens_at_basis == "official" for w in programme.windows):
        programme.parse_status = "parsed"
    return True


def _parse_programmes(
    html: str,
    date_rules: _Calendar,
) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    programmes: dict[str, DiscoveredProgramme] = {}
    for link in soup.find_all("a", href=True):
        href = urljoin(CATALOG_URL, link["href"]).split("#", 1)[0]
        url = urlparse(href)
        if url.scheme != "https" or url.netloc != urlparse(CATALOG_URL).netloc:
            continue
        if not url.path.startswith(_PROGRAMME_PATH):
            continue
        route = url.path.removeprefix(_PROGRAMME_PATH).strip("/")
        code = route.partition("/")[0]
        name = _programme_name(link)
        if not name.startswith("MSc "):
            continue
        name = _CANONICAL_TITLES.get(route, name)
        title = name.removeprefix("MSc ")
        programme_id = f"tu-delft-{_slug(title)}-msc"
        separate_route = _SEPARATE_ROUTES.get(code)
        windows = [] if separate_route else _programme_windows(title, code, date_rules)
        deadline_text = separate_route or " ".join(
            [date_rules.opening.excerpt]
            + [w.deadline_evidence.excerpt for w in windows if w.deadline_evidence]
        )
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type="MSc",
            faculty="",
            department="",
            source_url=href,
            application_url=href if separate_route else APPLICATION_URL,
            windows=windows,
            deadline_text=deadline_text,
            parse_status="incomplete" if windows else "no-deadline",
        )
    return sorted(programmes.values(), key=lambda item: item.id)


def _programme_name(link: Tag) -> str:
    heading = link.select_one("h3")
    metadata = link.select_one(".label-keywords")
    if heading is not None and metadata is not None:
        language = metadata.get_text(" ", strip=True).split("|", 1)[0].strip()
        if language != "English":
            return ""
        name = _normalise_text(heading.get_text(" ", strip=True))
    else:
        label = _normalise_text(link.get_text(" ", strip=True))
        prefix = "English | 2 years | Full-time "
        if not label.startswith(prefix):
            return ""
        name = label.removeprefix(prefix)

    # Some catalogue headings append the institution to the programme name.
    return re.sub(r"\s+\|\s+TU Delft$", "", name, flags=re.I)


def _parse_date_rules(html: str, intake_year: int) -> _Calendar:
    soup = BeautifulSoup(html, "html.parser")
    rows = [row.find_all("td", recursive=False) for row in soup.select("tr")]
    rows = [row for row in rows if len(row) >= 2]

    def find_row(label: str) -> list[Tag]:
        matches = [
            row
            for row in rows
            if label in _normalise_text(row[1].get_text(" ", strip=True))
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one TU Delft calendar row for {label!r}")
        return matches[0]

    opening = find_row("Intake of applications for MSc programmes")
    early = find_row("Application deadline for Non-EU/EFTA applicants")
    main = find_row("Application deadline EU/EFTA applicants")
    # A changed or missing list must not silently move early applicants into April.
    early_titles = frozenset(
        _normalise_text(li.get_text(" ", strip=True)).removeprefix("MSc ")
        for li in early[1].select("li")
    )
    if not early_titles or "" in early_titles:
        raise ValueError("TU Delft early deadline programme list is missing")
    return _Calendar(
        opening=_calendar_date(opening, intake_year - 1),
        early=_calendar_date(early, intake_year),
        main=_calendar_date(main, intake_year),
        early_programmes=early_titles,
    )


def _calendar_date(row: list[Tag], year: int) -> _CalendarDate:
    cell = _normalise_text(row[0].get_text(" ", strip=True))
    # A newly published year requires a fresh review of the cycle and intake.
    match = re.fullmatch(r"(\d{1,2} [A-Za-z]+)(?: \(\d{2}:\d{2} CES?T\))?", cell)
    if not match:
        raise ValueError(f"Unexpected TU Delft day/month cell: {cell}")
    day = datetime.strptime(match.group(1), "%d %B")
    return _CalendarDate(
        estimated_date=date(year, day.month, day.day).isoformat(),
        date_text=match.group(1),
        excerpt=_normalise_text(" ".join(c.get_text(" ", strip=True) for c in row)),
    )


def _programme_windows(
    title: str,
    code: str,
    rules: _Calendar,
) -> list[DiscoveredWindow]:
    def observed(
        label: str, category: str, deadline: _CalendarDate
    ) -> DiscoveredWindow:
        return DiscoveredWindow(
            round=label,
            applicant_categories=[category],
            opens_at=rules.opening.estimated_date,
            opens_at_basis="inferred-cycle-year",
            closes_at=deadline.estimated_date,
            source_url=DATES_URL,
            deadline_evidence=DeadlineObservation(
                basis="missing-year",
                excerpt=deadline.excerpt,
                date_text=deadline.date_text,
                source_url=DATES_URL,
            ),
        )

    if title in rules.early_programmes:
        return [
            observed(
                "Non-EU/EFTA early MSc deadline",
                "international-diploma-non-eu-efta",
                rules.early,
            ),
            observed(
                "EU/EFTA MSc deadline", "international-diploma-eu-efta", rules.main
            ),
        ]
    # Applied Geophysics explicitly directs Dutch applicants to the same route.
    category = "all" if code == "agp" else "international-diploma"
    return [observed("Main MSc deadline", category, rules.main)]


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _normalise_text(value: str) -> str:
    return " ".join(str(value).replace("\u00a0", " ").split())
