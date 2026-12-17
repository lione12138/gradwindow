from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from urllib.parse import urljoin

import httpx
import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

GUIDE_URL = (
    "https://sie.dlut.edu.cn/English/Scholarship1/CSC_Scholarship/"
    "Chinese_University_Program.htm"
)
CHINESE_GUIDE_URL = "https://sie.dlut.edu.cn/info/1180/2483.htm"
ENGLISH_GUIDE_URL = "https://sie.dlut.edu.cn/info/1180/2485.htm"
PRESIDENTIAL_GUIDE_URL = (
    "https://sie.dlut.edu.cn/English/Scholarship1/DUT_Scholarship/DUT_Scholarship.htm"
)
APPLICATION_URL = "http://iso.dlut.edu.cn/"
GROUP_ID = "dlut-international-master-admissions"
DATE = r"([A-Za-z]+ \d{1,2}, 20\d{2})"
CatalogueEntries = tuple[tuple[str, str, str], ...]
CatalogueFetcher = Callable[[tuple[str, str]], CatalogueEntries]
Period = tuple[str, str]


class CatalogueVerificationRequired(ValueError):
    """DUT's download requires interactive verification."""


class DLUTAdapter:
    university_id = "dalian-university-of-technology"
    catalog_url = CHINESE_GUIDE_URL
    application_url = APPLICATION_URL
    intake = "Varies by cycle"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (
        CHINESE_GUIDE_URL,
        ENGLISH_GUIDE_URL,
        GUIDE_URL,
        PRESIDENTIAL_GUIDE_URL,
    )
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = GROUP_ID
    superseded_group_ids = ("dlut-cgs-high-level-postgraduate-admissions",)

    def __init__(
        self,
        minimum_expected_programmes: int = 78,
        maximum_expected_programmes: int = 82,
        catalogue_fetcher: CatalogueFetcher | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.catalogue_fetcher = catalogue_fetcher or _fetch_catalogues
        self.catalogue_status = "ok"
        self.catalogue_granularity = "programme-level"
        self.catalogue_limitation_reason = ""

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        year, self_funded, scholarship, cn_url = _master_guide(
            fetcher(CHINESE_GUIDE_URL), "Chinese"
        )
        en_year, en_self, en_scholarship, en_url = _master_guide(
            fetcher(ENGLISH_GUIDE_URL), "English"
        )
        if (year, self_funded, scholarship) != (en_year, en_self, en_scholarship):
            raise ValueError("DUT Chinese and English master's guides disagree")
        if en_url == cn_url:
            raise ValueError("DUT master's catalogues have the same attachment URL")

        csc = _text(BeautifulSoup(fetcher(GUIDE_URL), "html.parser"))
        presidential = _text(
            BeautifulSoup(fetcher(PRESIDENTIAL_GUIDE_URL), "html.parser")
        )
        if (
            "Chinese Government Scholarship" not in csc
            or f"for the year {year}" not in csc
            or "Master's and PhD students" not in csc
            or "International Students Presidential Scholarship" not in presidential
            or f"{year} DUT International Student Master Programs" not in presidential
        ):
            raise ValueError("DUT scholarship guides do not match the master's cycle")
        csc_period = _period(csc, "Application Time From ", year)
        presidential_period = _period(
            presidential,
            r"Application Time Master Degree Students\s*、\s*Doctor Degree Students\s*[:：]\s*From ",
            year,
        )
        if csc_period != scholarship or presidential_period != scholarship:
            raise ValueError(
                "DUT scholarship periods disagree with the master's guides"
            )

        group = _admissions_group(year, self_funded, scholarship)
        opening = min(self_funded[0], scholarship[0])
        try:
            entries = self.catalogue_fetcher((cn_url, en_url))
        except CatalogueVerificationRequired as error:
            # Only the explicitly recognised challenge permits a deferred catalogue.
            # Never replace the previous programmes with an empty or one-language list.
            self.catalogue_status = "blocked"
            self.catalogue_granularity = "admissions-route-level"
            self.catalogue_limitation_reason = str(error)
            return DiscoveredCatalog(
                application_opens_at=opening,
                programmes=[group],
                diagnostics={"catalogueDeferred": True},
            )

        programmes = _programmes(entries, year)
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"DLUT catalogues contained {len(programmes)} master's programmes; "
                f"expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        if {p.source_url for p in programmes} != {CHINESE_GUIDE_URL, ENGLISH_GUIDE_URL}:
            raise ValueError("DUT catalogue is missing a teaching language")
        self.catalogue_status = "ok"
        self.catalogue_granularity = "programme-level"
        self.catalogue_limitation_reason = ""
        return DiscoveredCatalog(
            application_opens_at=opening,
            programmes=[*programmes, group],
        )


def _text(page: BeautifulSoup) -> str:
    text = normalise(page.get_text(" ", strip=True))
    if not re.search(r"http://iso\.dlut\.edu\.cn/?(?=\s|\)|$)", text):
        raise ValueError("DUT application portal changed")
    return text


def _period(text: str, label: str, year: int) -> Period:
    matches = re.findall(label + DATE + r" (?:[-–—]|to) " + DATE + r"\b", text, re.I)
    if len(matches) != 1:
        raise ValueError("DUT guide did not expose a unique exact application period")
    start, end = (datetime.strptime(value, "%B %d, %Y").date() for value in matches[0])
    if start > end or start.year < year - 1 or end.year != year:
        raise ValueError("DUT application period is outside the intake cycle")
    return start.isoformat(), end.isoformat()


def _master_guide(html: str, medium: str) -> tuple[int, Period, Period, str]:
    page = BeautifulSoup(html, "html.parser")
    text = _text(page)
    heading = re.search(rf"(20\d{{2}}) Master Programs? \({medium}-taught\)", text)
    if not heading or "Non-Chinese Citizen" not in text:
        raise ValueError("Missing DUT international master's guide")
    year = int(heading.group(1))
    if (
        f"Enrollment and registration for {year} will take place in early September"
        not in text
    ):
        raise ValueError("DUT autumn intake is not confirmed")
    self_funded = _period(
        text, r"Application Time Self-funded Application\s*[:：]\s*", year
    )
    scholarship = _period(text, r"Scholarship Application\s*[:：]\s*", year)
    links = [
        urljoin(CHINESE_GUIDE_URL, link["href"])
        for link in page.select("a[href]")
        if re.search(
            rf"【{year}】DUT International Master Majors List \({medium}-Taught\)\.pdf$",
            normalise(link.get_text(" ", strip=True)),
            re.I,
        )
    ]
    if len(links) != 1 or not links[0].startswith(
        "https://sie.dlut.edu.cn/system/_content/download.jsp?"
    ):
        raise ValueError("DUT master's guide lacks a matching catalogue attachment")
    return year, self_funded, scholarship, links[0]


def _admissions_group(
    year: int, self_funded: Period, scholarship: Period
) -> DiscoveredProgramme:
    windows = [
        DiscoveredWindow(
            round=label,
            applicant_categories=[category],
            opens_at=period[0],
            closes_at=period[1],
            intake=f"Autumn {year}",
            source_url=source,
            opens_at_basis="official",
        )
        for label, category, period, source in (
            ("Self-funded", "international-students", self_funded, CHINESE_GUIDE_URL),
            (
                "Chinese Government Scholarship postgraduate round",
                "chinese-government-scholarship",
                scholarship,
                GUIDE_URL,
            ),
            (
                "DUT International Students Presidential Scholarship",
                "international-students",
                scholarship,
                PRESIDENTIAL_GUIDE_URL,
            ),
        )
    ]
    return DiscoveredProgramme(
        id=GROUP_ID,
        name="International master's admissions",
        degree_type="Master",
        faculty="School of International Education",
        department="International master's programmes",
        source_url=CHINESE_GUIDE_URL,
        application_url=APPLICATION_URL,
        windows=windows,
        deadline_text=(
            f"DUT's Chinese- and English-taught master's guides for {year} list "
            f"self-funded applications from {self_funded[0]} to {self_funded[1]}. "
            f"The Chinese Government and DUT Presidential scholarship guides confirm "
            f"the master's scholarship period from {scholarship[0]} to {scholarship[1]}."
        ),
        parse_status="parsed",
        retrieval_method="official-international-master-guides-html",
        evidence_quality="official-full-text",
    )


def _programmes(entries: CatalogueEntries, year: int) -> list[DiscoveredProgramme]:
    programmes: dict[str, DiscoveredProgramme] = {}
    for raw_faculty, raw_name, raw_medium in entries:
        faculty = normalise(raw_faculty)
        name = normalise(raw_name)
        medium = normalise(raw_medium)
        if not faculty or not name or medium not in {"Chinese", "English"}:
            continue
        programme_id = f"dlut-{slug(faculty)}-{slug(name)}-{slug(medium)}"
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=f"{name} ({medium}-medium)",
            degree_type="Master",
            faculty=faculty,
            department=faculty,
            source_url=CHINESE_GUIDE_URL if medium == "Chinese" else ENGLISH_GUIDE_URL,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                "Programme is listed in Dalian University of Technology's "
                f"official {year} international master's catalogue. The shared "
                "application periods are represented once at programme-group scope."
            ),
            parse_status="no-deadline",
            retrieval_method="official-international-master-catalogue-pdf",
            evidence_quality="official-full-text",
        )
    return sorted(
        programmes.values(),
        key=lambda item: (item.faculty.casefold(), item.name.casefold()),
    )


def _fetch_catalogues(urls: tuple[str, str]) -> CatalogueEntries:
    entries: list[tuple[str, str, str]] = []
    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "application/pdf,application/octet-stream,*/*;q=0.8",
    }
    with httpx.Client(timeout=90, headers=headers) as client:
        for url, guide, medium, expected_pages in (
            (urls[0], CHINESE_GUIDE_URL, "Chinese", 3),
            (urls[1], ENGLISH_GUIDE_URL, "English", 2),
        ):
            client.headers["Referer"] = guide
            response = client.get(url)
            response.raise_for_status()
            content = response.content
            if (
                not content.startswith(b"%PDF")
                and len(content) < 25_000
                and "请输入验证码下载附件" in response.text
            ):
                raise CatalogueVerificationRequired(
                    "DUT requires interactive verification to download the master's "
                    "PDF catalogue. Only shared application windows were checked."
                )
            if not content.startswith(b"%PDF") or len(content) > 1_000_000:
                raise ValueError("DUT catalogue did not return a bounded PDF")
            faculty = "Dalian University of Technology"
            with pdfplumber.open(BytesIO(content)) as pdf:
                if len(pdf.pages) != expected_pages:
                    raise ValueError("DUT catalogue page count changed")
                for pdf_page in pdf.pages:
                    tables = pdf_page.extract_tables()
                    if not tables:
                        raise ValueError(
                            "DUT catalogue contained a page without a table"
                        )
                    for row in tables[0]:
                        if len(row) < 6:
                            continue
                        if row[2] and "Faculty & School" not in normalise(row[2]):
                            faculty = normalise(row[2])
                        name = normalise(row[5] or "")
                        teaching = normalise(row[3] or "")
                        if name and medium in teaching:
                            entries.append((faculty, name, medium))
    return tuple(entries)
