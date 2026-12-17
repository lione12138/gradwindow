from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)

UNIVERSITY_ID = "lund-university"
CATALOG_URL = (
    "https://www.lunduniversity.lu.se/study/courses-programmes/%2A/educations/"
    "1/EducationsFilterByType-programme/"
)
APPLICATION_URL = "https://www.lunduniversity.lu.se/study/admission-degree-studies/applying-studies-when-apply"
AUTUMN_DATES_URL = "https://www.universityadmissions.se/en/key-dates-and-deadlines/autumn-semester-dates/"
EXISTING_MACHINE_LEARNING_ID = "lund-machine-learning-systems-control-msc"


class LundAdapter(BaseProgrammeAdapter):
    """Discover every master's result in Lund's official programme search."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (APPLICATION_URL, AUTUMN_DATES_URL)

    def __init__(self, minimum_expected_programmes: int = 120) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        first_page = fetcher(CATALOG_URL)
        last_page = _last_page(first_page)
        pages = [first_page]
        pages.extend(fetcher(_page_url(page)) for page in range(2, last_page + 1))
        catalog = self.parse_pages(pages, require_totals=True)
        guide = BeautifulSoup(fetcher(APPLICATION_URL), "html.parser")
        if not guide.select_one(
            'a[href="https://www.universityadmissions.se/en/key-dates-and-deadlines/"]'
        ):
            return catalog
        dates = _first_round(fetcher(AUTUMN_DATES_URL))
        if not dates:
            return catalog

        def check(programme: DiscoveredProgramme) -> None:
            _check_intake(programme, fetcher(programme.source_url), *dates)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(check, catalog.programmes))
        return catalog

    def parse_pages(
        self, pages: list[str], *, require_totals: bool = False
    ) -> DiscoveredCatalog:
        programmes: dict[str, DiscoveredProgramme] = {}
        totals: set[int] = set()
        seen_urls: set[str] = set()
        count = 0
        for html in pages:
            soup = BeautifulSoup(html, "html.parser")
            hits = soup.select("li.hit--educations")
            count += len(hits)
            has_total = False
            for label in soup.select("span[aria-live]"):
                match = re.fullmatch(
                    r"Showing (\d+) of (\d+) hits", _normalise(label.text)
                )
                if match:
                    has_total = True
                    totals.add(int(match[2]))
                    if int(match[1]) != len(hits):
                        raise ValueError("Lund returned an incomplete result page")
            if require_totals and not has_total:
                raise ValueError("Lund returned an incomplete search without a total")
            for hit in hits:
                metadata = hit.select_one(".education-course-points")
                link = hit.select_one("h3 a[href]")
                if metadata is None or link is None:
                    raise ValueError("Lund returned an incomplete programme hit")
                source_url = urljoin(CATALOG_URL, str(link["href"]).strip())
                if (
                    not source_url.startswith("https://www.lunduniversity.lu.se/study/")
                    or source_url in seen_urls
                ):
                    raise ValueError("Lund returned an incomplete or duplicated search")
                seen_urls.add(source_url)
                level = _normalise(metadata.get_text(" ", strip=True)).lower()
                if level.startswith("bachelor's programme"):
                    continue
                if not level.startswith("master's programme"):
                    raise ValueError("Unrecognised Lund degree type")
                if not link.get_text(strip=True):
                    raise ValueError("Missing Lund programme name")
                name = _normalise(link.get_text(" ", strip=True))
                code = _programme_code(source_url)
                programme_id = (
                    f"lund-{code.lower()}-{_slug(name)}-master"
                    if code
                    else f"lund-{_slug(name)}-master"
                )
                if name.startswith("Machine Learning, Systems and Control"):
                    programme_id = EXISTING_MACHINE_LEARNING_ID
                if programme_id in programmes:
                    raise ValueError("Duplicate Lund programme ID")
                programmes[programme_id] = DiscoveredProgramme(
                    id=programme_id,
                    name=name,
                    degree_type=_degree_type(name),
                    faculty="Lund University",
                    department="Lund University",
                    source_url=source_url,
                    application_url=source_url,
                    windows=[],
                    deadline_text=(
                        "Lund's official search identifies this as a master's "
                        "programme. Application rounds and dates are published on "
                        "the programme page and the national admissions service; no "
                        "exact opening-and-closing pair is inferred."
                    ),
                    parse_status="no-deadline",
                    retrieval_method="official-programme-search-pagination",
                    evidence_quality="official-full-text",
                )
        # The displayed total includes bachelor's programmes. Check it before
        # filtering and keep a floor for a changed or incomplete search filter.
        if totals and totals != {count}:
            raise ValueError(
                f"Lund returned an incomplete search ({count} hits, expected {totals})"
            )
        result = sorted(programmes.values(), key=lambda item: item.name)
        if len(result) < self.minimum_expected_programmes:
            raise ValueError(
                f"Lund's official search contained {len(result)} master's "
                f"programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=result)


def _first_round(html: str) -> tuple[date, date] | None:
    soup = BeautifulSoup(html, "html.parser")
    headings = soup.find_all(
        ["h2", "h3"], string=re.compile(r"^\s*First admissions round\s*$")
    )
    if len(headings) != 1:
        return None
    table = headings[0].find_next(["h2", "h3", "table"])
    if not table or table.name != "table":
        return None
    starts, ends = [], []
    for row in table.select("tr"):
        cells = [_normalise(td.get_text(" ", strip=True)) for td in row.select("td")]
        if len(cells) != 2:
            continue
        when, event = cells
        if event == "Application round opens":
            starts.append(when)
        elif event.split(" +")[0] == "Application deadline":
            ends.append(when)
    if len(starts) != 1 or len(ends) != 1:
        return None
    start = re.fullmatch(r"(\d{1,2}) October (20\d{2})", starts[0])
    end = re.fullmatch(r"(\d{1,2}) January (20\d{2})", ends[0])
    if not start or not end or int(start[2]) + 1 != int(end[2]):
        return None
    return date(int(start[2]), 10, int(start[1])), date(int(end[2]), 1, int(end[1]))


def _check_intake(
    programme: DiscoveredProgramme, html: str, start: date, end: date
) -> None:
    # Art and joint programmes can use different rounds. Match the national
    # portal, semester code and deadline in the same programme intake.
    soup = BeautifulSoup(html, "html.parser")
    for tab in soup.select(".tabs-bar__wide"):
        heading = tab.select_one(".tabs-bar__wide__header")
        if not heading or _normalise(heading.get_text(" ", strip=True)) != (
            f"Autumn Semester {end.year} Apply by {end.day} January."
        ):
            continue
        for link in tab.select("a[href]"):
            url = urlparse(str(link["href"]))
            query = parse_qs(url.query)
            if (
                url.scheme != "https"
                or url.netloc != "www.universityadmissions.se"
                or url.path != "/intl/addtobasket"
                or query.get("period") != [f"HT_{end.year}"]
                or not re.fullmatch(r"LU-[0-9]+", query.get("id", [""])[0])
            ):
                continue
            programme.windows = [
                DiscoveredWindow(
                    round="First admissions round",
                    intake=f"Autumn {end.year}",
                    opens_at=start.isoformat(),
                    closes_at=end.isoformat(),
                    applicant_categories=["international-students"],
                    opens_at_basis="official",
                    source_url=programme.source_url,
                )
            ]
            programme.parse_status = "parsed"
            programme.deadline_text = (
                f"Lund confirms the autumn {end.year} national application route and "
                f"{end.isoformat()} deadline. The international first round opens "
                f"{start.isoformat()} according to {AUTUMN_DATES_URL}"
            )
            return


def _last_page(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    pages = []
    for link in soup.find_all("a", href=True):
        match = re.search(r"/educations/(\d+)/", str(link.get("href", "")))
        if match:
            pages.append(int(match.group(1)))
    return max(pages, default=1)


def _page_url(page: int) -> str:
    return CATALOG_URL.replace("/educations/1/", f"/educations/{page}/")


def _programme_code(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    match = re.search(r"-([A-Z0-9]{4,8})$", path)
    return match.group(1) if match else ""


def _degree_type(name: str) -> str:
    lower = name.lower()
    if "master of science" in lower:
        return "MSc"
    if "master of arts" in lower:
        return "MA"
    return "Master"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")


def _normalise(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()
