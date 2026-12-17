from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from urllib.parse import urljoin, urlsplit

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

GUIDE_URL = "https://ic.ustc.edu.cn/?abroad=75"
FELLOWSHIP_URL = "https://ic.ustc.edu.cn/?abroad=ustc-fellowship-for-masters-programs"
APPLICATION_URL = "https://isa.ustc.edu.cn/#/"
_PAGE_ROWS = {"Chinese": [17, 20, 21, 11], "English": [14]}
_HEADER = [
    "Major (First-level discipline)",
    "专业（一级学科）",
    "Research Field",
    "研究方向",
]
_SCHOLARSHIPS = {
    "A": "CAS-ANSO Scholarship",
    "B": "Chinese Government Scholarship",
    "C": "USTC Scholarship",
}
_DATE = r"([A-Za-z]+ \d{1,2}, 20\d{2})"
_PERIOD = rf"{_DATE}\s*[-–—]\s*{_DATE}"
_NOTE = "must have obtained their bachelor's degree before August 31, 2024"
Table = list[list[str | None]]


class USTCAdapter:
    university_id = "university-of-science-and-technology-of-china"
    catalog_url = GUIDE_URL
    application_url = APPLICATION_URL
    window_watch_urls = (GUIDE_URL, FELLOWSHIP_URL)
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    intake = "2027 intake"
    minimum_expected_programmes = 65
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "ustc-international-postgraduate-admissions"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        guide = BeautifulSoup(fetcher(GUIDE_URL), "html.parser")
        text = _clean(guide.get_text(" ", strip=True))
        totals = re.findall(
            r"USTC offers (\d+) master's programs for international students", text
        )
        if (
            len(totals) != 1
            or "Applicants must be non-Chinese citizens" not in text
            or not guide.find("a", href=APPLICATION_URL)
            or not guide.find("a", href=FELLOWSHIP_URL)
        ):
            raise ValueError(
                "USTC international master's guide or application route changed"
            )
        windows = _windows(guide, fetcher(FELLOWSHIP_URL))
        courses: dict[str, DiscoveredProgramme] = {}
        for medium in _PAGE_ROWS:
            url = _catalogue_link(guide, medium)
            for major, field in _entries(url, medium):
                restricted = field.endswith("*")
                major, field = major.rstrip("*"), field.rstrip("*")
                name = field if major == field else f"{major}: {field}"
                key = f"ustc-{slug(name)}-master"
                previous = courses.get(key)
                if previous and (previous.source_url == url or previous.name != name):
                    raise ValueError(f"USTC catalogue repeated {key}")
                # A research field offered in both languages is one programme.
                language = "Chinese and English" if previous else medium
                courses[key] = DiscoveredProgramme(
                    id=key,
                    name=name,
                    degree_type="Master",
                    faculty=major,
                    department="",
                    source_url=GUIDE_URL if previous else url,
                    application_url=APPLICATION_URL,
                    windows=[],
                    deadline_text=(
                        f"USTC 2027 international master's catalogue. Teaching language: {language}. "
                        "Application periods are tracked at group level."
                        + (f" Applicants {_NOTE}." if restricted else "")
                    ),
                    parse_status="no-deadline",
                    retrieval_method="official-master-discipline-pdf",
                    evidence_quality="official-full-text",
                )
        if len(courses) < self.minimum_expected_programmes or len(courses) != int(
            totals[0]
        ):
            raise ValueError(
                f"USTC catalogue contained {len(courses)} fields, guide lists {totals[0]}"
            )
        programmes = sorted(courses.values(), key=lambda p: p.name.casefold())
        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International master's admissions",
                degree_type="Master",
                faculty="International College",
                department="",
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text="USTC's 2027 international master's guide and fellowship page list separate online application periods for general admission and each scholarship type. Type B also requires a CSC application.",
                parse_status="parsed",
                retrieval_method="official-master-admission-guide-html",
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=windows[0].opens_at, programmes=programmes
        )


def _clean(text: str) -> str:
    return normalise(text).replace("’", "'")


def _catalogue_link(guide: BeautifulSoup, medium: str) -> str:
    title = (
        f"2027 Master's Programs for International Students at USTC ({medium}-Taught)"
    )
    links = {
        urljoin(GUIDE_URL, str(link["href"]))
        for link in guide.select("a[href]")
        if _clean(link.get_text(" ", strip=True)) == title
    }
    if len(links) != 1:
        raise ValueError(f"USTC needs a single 2027 {medium} programme list")
    url = links.pop()
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc != "ic.ustc.edu.cn"
        or not parts.path.startswith("/wp-content/uploads/")
        or not parts.path.endswith(".pdf")
    ):
        raise ValueError("Unexpected USTC catalogue URL")
    return url


def _entries(url: str, medium: str) -> list[tuple[str, str]]:
    title, pages = _fetch_pdf(url)
    if (
        f"2027 List of Master's Programs for International Students at USTC (Taught in {medium})"
        not in _clean(title)
    ):
        raise ValueError("USTC catalogue year or language mismatch")
    entries = []
    counts = []
    for index, page in enumerate(pages):
        if not page or [_clean(v or "") for v in page[0]] != _HEADER:
            raise ValueError("USTC catalogue headers changed")
        rows = page[1:]
        if index == len(pages) - 1:
            note = (
                _clean(rows[-1][0] or "").replace("August31", "August 31")
                if rows
                else ""
            )
            if _NOTE not in note or any(rows[-1][1:]):
                raise ValueError("USTC catalogue eligibility note changed")
            rows = rows[:-1]
        counts.append(len(rows))
        major = ""
        for row in rows:
            if len(row) != 4 or bool(row[0]) != bool(row[1]):
                raise ValueError("USTC programme row is incomplete")
            if row[0]:
                major = _clean(row[0])
            field = _clean(row[2] or "").replace(
                "StateElectronics", "State Electronics"
            )
            if (
                not major
                or not field
                or not row[3]
                or major.endswith("*") != field.endswith("*")
            ):
                raise ValueError(
                    "USTC programme is missing its major, field or eligibility marker"
                )
            entries.append((major, field))
    if counts != _PAGE_ROWS[medium] or len(set(entries)) != len(entries):
        raise ValueError(f"USTC {medium} catalogue was incomplete or duplicated")
    return entries


def _fetch_pdf(url: str) -> tuple[str, list[Table]]:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=45,
        max_bytes=4_000_000,
        accept="application/pdf,application/octet-stream,*/*;q=0.8",
    )
    if page.truncated or not page.raw_bytes.startswith(b"%PDF"):
        raise ValueError("USTC catalogue did not return a bounded PDF")
    with pdfplumber.open(BytesIO(page.raw_bytes)) as pdf:
        pages = []
        for sheet in pdf.pages:
            tables = sheet.extract_tables()
            if len(tables) != 1:
                raise ValueError("USTC catalogue needs exactly one table per page")
            pages.append(tables[0])
        return pdf.pages[0].extract_text(), pages


def _windows(guide: BeautifulSoup, html: str) -> list[DiscoveredWindow]:
    schedules = []
    for row in guide.select("table tr"):
        cells = [_clean(c.get_text(" ", strip=True)) for c in row.select("th,td")]
        if len(cells) == 3 and cells[0] == "Online Application":
            schedules.append(cells[1])
    if len(schedules) != 1 or not (match := re.fullmatch(_PERIOD, schedules[0])):
        raise ValueError("USTC online application period missing or ambiguous")
    windows = [_window("International master's admissions", match.groups(), GUIDE_URL)]
    page = BeautifulSoup(html, "html.parser")
    sections = re.split(
        r"\bType ([A-C]) I\. Scholarship Coverage\b",
        _clean(page.get_text(" ", strip=True)),
    )
    if sections[1::2] != list(_SCHOLARSHIPS) or not page.find(
        "a", href=APPLICATION_URL
    ):
        raise ValueError("USTC fellowship page changed")
    for kind, section in zip(sections[1::2], sections[2::2], strict=True):
        name = _SCHOLARSHIPS[kind]
        periods = re.findall(rf"Application Time\s*:\s*{_PERIOD}\b", section)
        if (
            f"Type {kind}: {name}." not in sections[0]
            or "2027 USTC Admission for International Master's Programs" not in section
            or len(periods) != 1
        ):
            raise ValueError("USTC fellowship dates or eligibility changed")
        windows.append(
            _window(
                f"Master's fellowship Type {kind} – {name}",
                periods[0],
                FELLOWSHIP_URL,
                csc=kind == "B",
            )
        )
    return windows


def _window(
    label: str, dates: tuple[str, str], source: str, *, csc: bool = False
) -> DiscoveredWindow:
    start, end = (datetime.strptime(value, "%B %d, %Y").date() for value in dates)
    if start.year < 2026 or end.year != 2027 or start > end:
        raise ValueError("USTC application period conflicts with the 2027 intake")
    return DiscoveredWindow(
        round=label,
        applicant_categories=[
            "chinese-government-scholarship" if csc else "international-students"
        ],
        opens_at=start.isoformat(),
        closes_at=end.isoformat(),
        opens_at_basis="official",
        intake=USTCAdapter.intake,
        source_url=source,
    )
