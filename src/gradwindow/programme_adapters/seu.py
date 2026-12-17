from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Callable
from io import BytesIO
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_PAGE_URL = "https://cis.seu.edu.cn/hwenglish/13998/list.htm"
GUIDE_URL = "https://cis.seu.edu.cn/hwenglish/2025/1125/c14041a546671/page.htm"
CSC_URL = "https://cis.seu.edu.cn/hwenglish/2026/1021/c14041a586981/page.htm"
APPLICATION_URL = "http://fs.seu.edu.cn/"
# Both guides are image-based. Recheck pages 2 and 5 of the general guide
# and pages 2, 3, 8 and 9 of the CSC guide before accepting a new digest.
EXPECTED_GUIDE_SHA256 = (
    "74e5308d118915a97a980688ac9c6c37c0a41d5b82cc226dbbe5b2a4d33c3b84"
)

CSC_SHA256 = "2d04dc978b7db3b67e2d8010f6d2333b7ef170dbe759db1943620028953b9541"

CatalogueEntries = tuple[tuple[str, str, str], ...]
CatalogueFetcher = Callable[[str], CatalogueEntries]
GuideHashFetcher = Callable[[str], str]


class SEUAdapter:
    university_id = "southeast-university"
    catalog_url = CATALOG_PAGE_URL
    application_url = APPLICATION_URL
    intake = "Autumn 2027"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_PAGE_URL, GUIDE_URL, CSC_URL)
    catalogue_limitation_reason = (
        "The general 2027 guide gives months only. Exact dates apply solely to "
        "the SEU application for programmes listed in the CSC high-level guide."
    )
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "seu-csc-high-level-postgraduate-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 83,
        maximum_expected_programmes: int = 83,
        catalogue_fetcher: CatalogueFetcher | None = None,
        guide_hash_fetcher: GuideHashFetcher | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.catalogue_fetcher = catalogue_fetcher or _fetch_catalogue
        self.guide_hash_fetcher = guide_hash_fetcher or _fetch_guide_hash

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalogue_pdf_url = _embedded_pdf_url(
            fetcher(CATALOG_PAGE_URL), CATALOG_PAGE_URL
        )
        programmes = _programmes(self.catalogue_fetcher(catalogue_pdf_url))
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"SEU catalogue contained {len(programmes)} master's programmes; "
                f"expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        for url, expected in (
            (GUIDE_URL, EXPECTED_GUIDE_SHA256),
            (CSC_URL, CSC_SHA256),
        ):
            pdf_url = _embedded_pdf_url(fetcher(url), url)
            if self.guide_hash_fetcher(pdf_url) != expected:
                raise ValueError(f"SEU 2027 guide needs fresh visual review: {url}")
        programmes.append(_scholarship_group())
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _embedded_pdf_url(html: str, page_url: str) -> str:
    nodes = BeautifulSoup(html, "html.parser").select("[pdfsrc]")
    if len(nodes) == 1:
        url = urljoin(page_url, str(nodes[0]["pdfsrc"]))
        if re.fullmatch(r"https://cis\.seu\.edu\.cn/_upload/article/[\w/-]+\.pdf", url):
            return url
    raise ValueError(f"SEU page must expose one official PDF: {page_url}")


def _programmes(entries: CatalogueEntries) -> list[DiscoveredProgramme]:
    programmes: dict[str, DiscoveredProgramme] = {}
    for raw_faculty, raw_name, _duration in entries:
        faculty = normalise(raw_faculty)
        name = normalise(raw_name)
        if not faculty or not name:
            raise ValueError("SEU programme has no faculty or name")
        programme_id = f"seu-{slug(faculty)}-{slug(name)}-master"
        if programme_id in programmes:
            raise ValueError(f"SEU duplicate programme: {programme_id}")
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type="Master",
            faculty=faculty,
            department="",
            source_url=CATALOG_PAGE_URL,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                "The 2027 SEU postgraduate guide gives months only for general "
                "applications. The separate CSC high-level scholarship covers "
                "only its own list of eligible programmes."
            ),
            parse_status="no-deadline",
            retrieval_method="official-international-master-catalogue-pdf",
            evidence_quality="official-full-text",
        )
    return sorted(
        programmes.values(),
        key=lambda item: (item.faculty.casefold(), item.name.casefold()),
    )


def _scholarship_group() -> DiscoveredProgramme:
    return DiscoveredProgramme(
        id=SEUAdapter.known_programme_window_scope_id,
        name="Chinese Government Scholarship high-level postgraduate programme",
        degree_type="Master/Doctoral",
        faculty="College of International Students",
        department="",
        source_url=CSC_URL,
        application_url=APPLICATION_URL,
        windows=[
            DiscoveredWindow(
                round="CSC Type B high-level postgraduate programme (SEU submission)",
                applicant_categories=["chinese-government-scholarship"],
                opens_at="2026-11-01",
                closes_at="2027-02-28",
                intake=SEUAdapter.intake,
                source_url=CSC_URL,
                opens_at_basis="official",
            )
        ],
        deadline_text=(
            "SEU's 2027 CSC high-level guide lists the November 1, 2026 to "
            "February 28, 2027 application period on page 2. Eligible master's "
            "programmes are on page 3. Apply through SEU first. The subsequent "
            "CSC submission follows the pre-admission letter (pages 8–9)."
        ),
        parse_status="parsed",
        retrieval_method="official-2027-image-pdf-visually-verified",
        evidence_quality="official-full-text",
        evidence_document_hash=CSC_SHA256,
    )


def _fetch_catalogue(url: str) -> CatalogueEntries:
    content = _fetch_pdf(url, max_bytes=1_000_000)
    with pdfplumber.open(BytesIO(content)) as pdf:
        if len(pdf.pages) != 4:
            raise ValueError("SEU master's catalogue page count changed")
        pages = []
        for page in pdf.pages:
            tables = page.extract_tables({"text_x_tolerance": 1})
            if len(tables) != 1:
                raise ValueError("SEU expects one master's table per page")
            pages.append(tables[0])

    # Page 5 of the reviewed guide corroborates the standalone catalogue,
    # whose attachment filename still says 2026.
    entries = _catalogue_rows(pages)
    if (
        [len(rows) for rows in pages] != [23, 23, 24, 14]
        or len({school for school, _, _ in entries}) != 26
        or Counter(years for _, _, years in entries) != {"2": 2, "3": 81}
        or sum(major.endswith("(English-taught)") for _, major, _ in entries) != 19
    ):
        raise ValueError("SEU 2027 master's catalogue totals changed")
    return entries


def _catalogue_rows(pages: list[list[list[str | None]]]) -> CatalogueEntries:
    header = ["School/College/Dept.", "Specialty", "Duration (years)"]
    if not pages or not pages[0] or pages[0][0] != header:
        raise ValueError("SEU master's catalogue headings changed")
    faculty = ""
    entries = []
    for index, rows in enumerate(pages):
        # The first row after a page break can continue the previous faculty.
        for row in rows[1:] if index == 0 else rows:
            if len(row) != 3:
                raise ValueError("SEU master's table has incomplete columns")
            school, name, duration = (normalise(cell or "") for cell in row)
            faculty = school or faculty
            if not faculty or not name or duration not in {"2", "3"}:
                raise ValueError("SEU master's programme has incomplete data")
            name = re.sub(r"-\s+", "-", name).replace("）", ")")
            name = re.sub(r"(?<=\w)\(", " (", name)
            entries.append((faculty, name, duration))
    return tuple(entries)


def _fetch_guide_hash(url: str) -> str:
    return hashlib.sha256(_fetch_pdf(url, max_bytes=10_000_000)).hexdigest()


def _fetch_pdf(url: str, *, max_bytes: int) -> bytes:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=90,
        max_bytes=max_bytes,
        accept="application/pdf,application/octet-stream,*/*;q=0.8",
    )
    if page.truncated or not page.raw_bytes.startswith(b"%PDF"):
        raise ValueError("SEU source did not return a bounded PDF")
    return page.raw_bytes
