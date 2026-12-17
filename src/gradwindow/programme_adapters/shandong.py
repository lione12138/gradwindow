from __future__ import annotations

import re
from collections.abc import Callable
from io import BytesIO
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import DiscoveredCatalog, DiscoveredProgramme, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = (
    "https://istudy.sdu.edu.cn/English/Programs/Degree_Programs/Master_Programs.htm"
)
GUIDE_LIST_URL = "https://istudy.sdu.edu.cn/English/Application_Information.htm"
APPLICATION_URL = "http://www.apply.sdu.edu.cn/"
_GUIDE_TITLE = re.compile(
    r"(20\d{2}) Application Instructions for International Students "
    r"\(Master Programs\) at Shandong University"
)
_PDF_URL = re.compile(r"https://istudy\.sdu\.edu\.cn/__local/[\w/.-]+\.pdf")
_GUIDE_URL = re.compile(r"https://istudy\.sdu\.edu\.cn/info/1291/\d+\.htm")
_HEADERS = [
    "School/College",
    "Campus",
    "Academic Program",
    "School Length",
    "Tuition (RMB/year)",
]

Entry = tuple[str, str, str, str]
Rows = list[list[str | None]]
CatalogueFetcher = Callable[[str, int], tuple[Entry, ...]]


class ShandongAdapter:
    university_id = "shandong-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_LIST_URL,)
    catalogue_limitation_reason = (
        "Shandong's application instructions use images. Review the official "
        "guide manually before recording any application dates."
    )

    def __init__(
        self,
        minimum_expected_programmes: int = 66,
        maximum_expected_programmes: int = 66,
        catalogue_fetcher: CatalogueFetcher | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.catalogue_fetcher = catalogue_fetcher or _fetch_catalogue

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        url = _catalogue_url(fetcher(CATALOG_URL))
        year, guide = _latest_guide(fetcher(GUIDE_LIST_URL))
        _verify_image_guide(fetcher(guide), year)
        entries = self.catalogue_fetcher(url, year)
        programmes = _programmes(entries, url, year)
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"Shandong catalogue contained {len(programmes)} master's "
                f"programmes; expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=programmes,
            warnings=[
                {"reason": "image-guide-needs-manual-review", "sourceUrl": guide}
            ],
        )


def _catalogue_url(html: str) -> str:
    links = {
        urljoin(CATALOG_URL, str(frame["src"]))
        for frame in BeautifulSoup(html, "html.parser").select("iframe[src]")
    }
    if len(links) != 1 or not _PDF_URL.fullmatch(url := links.pop()):
        raise ValueError("Shandong master's page needs one official PDF iframe")
    return url


def _latest_guide(html: str) -> tuple[int, str]:
    links: dict[int, set[str]] = {}
    for link in BeautifulSoup(html, "html.parser").select("a[title][href]"):
        match = _GUIDE_TITLE.fullmatch(normalise(str(link["title"])))
        if match:
            url = urljoin(GUIDE_LIST_URL, str(link["href"]))
            links.setdefault(int(match[1]), set()).add(url)
    if not links:
        raise ValueError("Shandong has no international master's guide")
    year = max(links)
    if len(links[year]) != 1 or not _GUIDE_URL.fullmatch(url := links[year].pop()):
        raise ValueError(f"Shandong needs one official {year} master's guide")
    return year, url


def _verify_image_guide(html: str, year: int) -> None:
    soup = BeautifulSoup(html, "html.parser")
    title = normalise(soup.title.get_text(" ", strip=True) if soup.title else "")
    match = _GUIDE_TITLE.match(title)
    content = soup.select_one(".v_news_content")
    if not match or int(match[1]) != year or not content:
        raise ValueError("Shandong application guide does not match the listing")
    images = {img["src"] for img in content.select('img[src^="/__local/"]')}
    if len(images) != 8 or not content.find("a", href=APPLICATION_URL):
        raise ValueError("Shandong's image-only application guide changed")


def _programmes(
    entries: tuple[Entry, ...], url: str, year: int
) -> list[DiscoveredProgramme]:
    programmes: dict[str, DiscoveredProgramme] = {}
    for faculty, campus, name, medium in entries:
        programme_id = f"shandong-{slug(faculty)}-{slug(name)}-{slug(medium)}"
        if programme_id in programmes:
            raise ValueError(f"Shandong catalogue repeated {programme_id}")
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=f"{name} ({medium}-medium)",
            degree_type="Master",
            faculty=faculty,
            department=campus,
            source_url=url,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                "Programme is listed in Shandong University's official "
                f"{year}-{year + 1} international master's catalogue. "
                "The application guide requires manual review of the dates in its images."
            ),
            parse_status="no-deadline",
            retrieval_method="official-international-master-catalogue-pdf",
            evidence_quality="official-full-text",
        )
    return sorted(
        programmes.values(),
        key=lambda item: (item.faculty.casefold(), item.name.casefold()),
    )


def _fetch_catalogue(url: str, year: int) -> tuple[Entry, ...]:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=90,
        max_bytes=2_000_000,
        accept="application/pdf,application/octet-stream,*/*;q=0.8",
    )
    if page.truncated or not page.raw_bytes.startswith(b"%PDF"):
        raise ValueError("Shandong catalogue did not return a bounded PDF")

    entries: list[Entry] = []
    with pdfplumber.open(BytesIO(page.raw_bytes)) as pdf:
        if len(pdf.pages) != 4:
            raise ValueError("Shandong catalogue page count changed unexpectedly")
        for index, medium in ((0, "Chinese"), (2, "English")):
            title = (
                "List of Master Programs for International Students of "
                f"Shandong University ({year}-{year + 1}, in {medium} Medium)"
            )
            if not normalise(pdf.pages[index].extract_text(x_tolerance=1)).startswith(
                title
            ):
                raise ValueError(
                    f"Shandong {medium} catalogue title does not match the guide"
                )
            pair = []
            for pdf_page in pdf.pages[index : index + 2]:
                # The PDF has narrow word gaps. Default spacing joins words in
                # both the faculty and the programme names.
                tables = pdf_page.extract_tables({"text_x_tolerance": 1})
                if (
                    len(tables) != 1
                    or not tables[0]
                    or [normalise(c or "") for c in tables[0][0]] != _HEADERS
                ):
                    raise ValueError("Shandong catalogue table columns changed")
                pair.append(tables[0][1:])
            rows = _medium_rows(pair[0], pair[1], medium)
            if len(rows) != 33:
                raise ValueError(
                    f"Shandong {medium} catalogue expected 33 programmes, found {len(rows)}"
                )
            entries.extend(rows)
    return tuple(entries)


def _medium_rows(first: Rows, second: Rows, medium: str) -> list[Entry]:
    rows = [[normalise(cell or "") for cell in row] for row in first + second]
    if not first or not second or any(len(row) != 5 for row in rows):
        raise ValueError("Shandong catalogue has incomplete rows")
    # The final English programme on page 3 continues above the first
    # complete row on page 4. Its duration and fee appear only on page 3.
    last, tail = rows[len(first) - 1], rows[len(first)]
    if last[:3] == ["School of Civil", "Qianfoshan", "Civil and Hydraulic"]:
        if medium != "English" or tail != [
            "Engineering",
            "Campus, Jinan",
            "Engineering",
            "",
            "",
        ]:
            raise ValueError("Shandong civil engineering continuation is incomplete")
        last[:3] = [f"{a} {b}" for a, b in zip(last[:3], tail[:3], strict=True)]
        rows.pop(len(first))
    entries = []
    faculty = campus = ""
    for school, site, name, duration, _ in rows:
        if school or site:
            faculty, campus = school, site
        if (
            not faculty
            or not campus
            or not name
            or duration not in {"2 years", "3 years"}
        ):
            raise ValueError("Shandong catalogue contains an incomplete programme")
        entries.append((faculty, campus, name, medium))
    return entries
