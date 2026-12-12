from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from datetime import date
from io import BytesIO
from urllib.parse import urljoin, urlparse

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "fudan-university"
CATALOG_URL = "https://iso.fudan.edu.cn/isoenglish/EnglishwTaughtProgram/list.htm"
GRADUATE_LIST_URL = "https://iso.fudan.edu.cn/isoenglish/51328/list.htm"
CHINESE_CATALOG_LIST_URL = "https://iso.fudan.edu.cn/51270/list.htm"
APPLICATION_URL = "https://istudent.fudan.edu.cn/apply"

_ADMISSIONS_TITLE_RE = re.compile(
    r"(?P<year>20\d{2})\s+(?:Admission Information on English-taught "
    r"Postgraduate Programs|Postgraduate Admission Information for English-taught Programs)",
    re.IGNORECASE,
)
_ENGLISH_CATALOG_TITLE_RE = re.compile(
    r"(?P<year>20\d{2})\s+English-taught Master Programs", re.IGNORECASE
)
_CHINESE_CATALOG_TITLE_RE = re.compile(
    r"(?:复旦大学)?(?P<year>20\d{2})年(?:复旦大学)?外国留学生中文授课硕士研究生招生专业目录"
)
_CHINESE_ADMISSIONS_TITLE_RE = re.compile(
    r"(?P<year>20\d{2})年.*外国留学生.*中文授课项目招生简章"
)
_CHINESE_DEGREE_RE = re.compile(r"^[（(](?P<type>学术学位|专业学位)[）)]")
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTH_PATTERN = "|".join(month.title() for month in _MONTHS)
_PHASE_RE = re.compile(
    rf"(?:Phase\s+(?P<phase>One|Two)|Round\s+(?P<round>[12]))\s*:\s*(?:From\s+)?"
    rf"(?P<sm>{_MONTH_PATTERN})\s+(?P<sd>\d{{1,2}}),?\s+(?P<sy>20\d{{2}})"
    rf"\s*(?:to|[-–—])\s*"
    rf"(?P<em>{_MONTH_PATTERN})\s+(?P<ed>\d{{1,2}}),?\s+(?P<ey>20\d{{2}})",
    re.IGNORECASE,
)
_CHINESE_PHASE_RE = re.compile(
    r"第\s*(?P<phase>一|二)\s*阶段\s*[：:]\s*"
    r"(?P<sy>20\d{2})\s*年\s*(?P<sm>\d{1,2})\s*月\s*"
    r"(?P<sd>\d{1,2})\s*日\s*(?:至|[-–—])\s*"
    r"(?P<ey>20\d{2})\s*年\s*(?P<em>\d{1,2})\s*月\s*"
    r"(?P<ed>\d{1,2})\s*日"
)

# Exact current catalogue labels paired with their existing GradWindow slugs.
_ENGLISH_LEGACY_SLUGS = {
    "BRICS Countries and the Global South (MPB plus)": "master-program-in-brics-countries-and-the-global-south",
    "Chinese Business Law (LL.M. Program)": "fls-ll-m-program-in-chinese-business-law",
    "Chinese History and Culture": "master-program-of-chinese-history-and-culture",
    "Chinese Language and Culture": "master-program-of-chinese-language-and-culture",
    "Chinese Philosophy and Culture": "master-program-of-chinese-philosophy-and-culture",
    "Chinese Politics and Diplomacy": "master-program-of-chinese-politics-and-diplomacy",
    "Chinese Society and Public Policy": "master-program-of-chinese-society-and-public-policy",
    "Double Degree Program in Europe and Asia in Global Affairs (Sciences Po)": "fudan-sciences-po-double-degree-program-in-europe-and-asia-in-global-affairs",
    "Environmental Science and Engineering": "master-program-of-environmental-science-and-engineering",
    "Fudan IMBA Program": "international-mba-program",
    "Finance (International School of Finance)": "elite-master-of-finance-fisf",
    "Full-time Finance MBA": "full-time-finance-mba-program",
    "International Master of Public Administration": "master-program-of-public-administration-impa",
    "International Public Policy": "master-program-of-international-public-policy",
    "LSE-Fudan Double Degree in Global Political Economy": "fudan-lse-double-degree-in-global-political-economy",
    "LSE-Fudan Double Degree in Global Social Policy": "fudan-lse-double-degree-in-global-social-policy",
    "Master in Global Public Policy": "master-program-in-global-public-policy",
    "Materials and Chemical Engineering": "master-program-of-materials-and-chemical-engineering",
    "MIF-Master of International Finance": "master-program-of-finance",
    "Theoretical Physics": "master-program-in-theoretical-physics",
}
_ENGLISH_DIRECTIONS_ONLY = {
    "Department of Chemistry",
    "Department of Environmental Science and Engineering",
    "Institute of Modern Physics",
}

PdfRows = list[list[str | None]]


class FudanAdapter(BaseProgrammeAdapter):
    """Discover Fudan's current international master's catalogues."""

    university_id = UNIVERSITY_ID
    catalog_url = GRADUATE_LIST_URL
    application_url = APPLICATION_URL
    intake = "Latest published autumn international intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True

    def __init__(
        self,
        minimum_expected_english_programmes: int = 24,
        minimum_expected_chinese_programmes: int = 130,
        *,
        minimum_expected_pdf_rows: tuple[int, int] = (60, 550),
        minimum_expected_chinese_pdf_programmes: int = 100,
        pdf_table_fetcher: Callable[[str], tuple[str, PdfRows]] | None = None,
    ) -> None:
        self.minimum_expected_english_programmes = minimum_expected_english_programmes
        self.minimum_expected_chinese_programmes = minimum_expected_chinese_programmes
        self.minimum_expected_pdf_rows = minimum_expected_pdf_rows
        self.minimum_expected_chinese_pdf_programmes = (
            minimum_expected_chinese_pdf_programmes
        )
        self.pdf_table_fetcher = pdf_table_fetcher or _fetch_pdf_table

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        graduate_list = fetcher(GRADUATE_LIST_URL)
        intake_year, admissions_url = _latest_admissions_page(graduate_list)
        catalogue_url = _english_catalogue_page(graduate_list, intake_year)
        if catalogue_url:
            return self._parse_pdf_catalogues(
                fetcher, intake_year, catalogue_url, admissions_url
            )
        return self._parse_legacy_catalogues(fetcher, intake_year, admissions_url)

    def _parse_pdf_catalogues(
        self,
        fetcher: Callable[[str], str],
        year: int,
        english_url: str,
        admissions_url: str,
    ) -> DiscoveredCatalog:
        chinese_year, chinese_url, chinese_admissions_url = _latest_chinese_sources(
            fetcher(CHINESE_CATALOG_LIST_URL)
        )
        if chinese_year != year or _is_official_xlsx(chinese_url):
            raise ValueError(
                "Fudan English- and Chinese-taught PDF catalogues do not match"
            )

        english_pdf = _catalogue_pdf_url(
            fetcher(english_url), _ENGLISH_CATALOG_TITLE_RE, year
        )
        chinese_pdf = _catalogue_pdf_url(
            fetcher(chinese_url), _CHINESE_CATALOG_TITLE_RE, year
        )
        english_rows = _numbered_catalogue(
            *self.pdf_table_fetcher(english_pdf),
            _ENGLISH_CATALOG_TITLE_RE,
            year,
            self.minimum_expected_pdf_rows[0],
            columns=7,
        )
        chinese_rows = _numbered_catalogue(
            *self.pdf_table_fetcher(chinese_pdf),
            _CHINESE_CATALOG_TITLE_RE,
            year,
            self.minimum_expected_pdf_rows[1],
            columns=5,
        )
        english_programmes = _english_pdf_programmes(english_rows, english_pdf)
        chinese_programmes = _chinese_programmes(
            [_chinese_pdf_cells(row) for row in chinese_rows],
            source_url=chinese_pdf,
            source_format="PDF",
        )
        if len(english_programmes) < self.minimum_expected_english_programmes:
            raise ValueError(
                "Fudan English-taught PDF catalogue has too few distinct programmes"
            )
        if len(chinese_programmes) < self.minimum_expected_chinese_pdf_programmes:
            raise ValueError(
                "Fudan Chinese-taught PDF catalogue has too few distinct programmes"
            )

        english_guide = _admissions_pdf_url(
            fetcher(admissions_url), expected_year=year, taught_label="English-taught"
        )
        english_windows = _application_windows(
            fetcher(english_guide), intake_year=year, source_url=english_guide
        )
        for programme in english_programmes:
            programme.deadline_text = (
                f"The {year} international English-taught guide lists school-wide rounds "
                f"({_window_summary(english_windows)}). Confirm the programme's own "
                "application route and dates."
            )

        chinese_guide = _admissions_pdf_url(
            fetcher(chinese_admissions_url),
            expected_year=year,
            taught_label="Chinese-taught",
        )
        chinese_windows = _application_windows(
            fetcher(chinese_guide), intake_year=year, source_url=chinese_guide
        )
        for programme in chinese_programmes:
            if programme.degree_type == "Academic Master":
                programme.windows = list(chinese_windows)
                programme.deadline_text = (
                    f"Fudan's official {year} Chinese-taught postgraduate admissions "
                    f"brochure and catalogue cover this academic master's programme. "
                    f"{_window_summary(chinese_windows)}."
                )
                programme.parse_status = "parsed"
            else:
                programme.deadline_text = (
                    f"The {year} Chinese-taught catalogue lists this professional "
                    "master's route. Confirm its programme-specific application schedule."
                )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=sorted(
                [*english_programmes, *chinese_programmes], key=lambda item: item.id
            ),
        )

    def _parse_legacy_catalogues(
        self, fetcher: Callable[[str], str], intake_year: int, admissions_page_url: str
    ) -> DiscoveredCatalog:
        first_html = fetcher(CATALOG_URL)
        pages = [first_html]
        pages.extend(
            fetcher(catalog_page_url(page))
            for page in range(2, _page_count(first_html) + 1)
        )
        programmes_by_id = {
            programme.id: programme
            for page in pages
            for programme in _catalogue_programmes(page)
        }
        english_programmes = sorted(programmes_by_id.values(), key=lambda item: item.id)
        if len(english_programmes) < self.minimum_expected_english_programmes:
            raise ValueError(
                "Fudan official English-taught catalogue only contained "
                f"{len(english_programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_english_programmes}"
            )

        admissions_pdf_url = _admissions_pdf_url(
            fetcher(admissions_page_url),
            expected_year=intake_year,
            taught_label="English-taught",
        )
        english_windows = _application_windows(
            fetcher(admissions_pdf_url),
            intake_year=intake_year,
            source_url=admissions_pdf_url,
        )
        english_evidence = "; ".join(
            f"{window.round}: {window.opens_at} to {window.closes_at}"
            for window in english_windows
        )
        for programme in english_programmes:
            programme.windows = list(english_windows)
            programme.deadline_text = (
                f"Fudan's official {intake_year} English-taught postgraduate "
                f"admissions brochure publishes {english_evidence}."
            )
            programme.parse_status = "parsed"

        (
            chinese_year,
            chinese_catalog_url,
            chinese_admissions_page_url,
        ) = _latest_chinese_sources(fetcher(CHINESE_CATALOG_LIST_URL))
        if chinese_year != intake_year:
            raise ValueError(
                "Fudan English- and Chinese-taught catalogues published different years"
            )
        chinese_programmes = _chinese_catalogue_programmes(
            fetcher(chinese_catalog_url),
            source_url=chinese_catalog_url,
            expected_year=chinese_year,
        )
        if len(chinese_programmes) < self.minimum_expected_chinese_programmes:
            raise ValueError(
                "Fudan official Chinese-taught catalogue only contained "
                f"{len(chinese_programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_chinese_programmes}"
            )
        chinese_pdf_url = _admissions_pdf_url(
            fetcher(chinese_admissions_page_url),
            expected_year=chinese_year,
            taught_label="Chinese-taught",
        )
        chinese_windows = _application_windows(
            fetcher(chinese_pdf_url),
            intake_year=chinese_year,
            source_url=chinese_pdf_url,
        )
        chinese_evidence = "; ".join(
            f"{window.round}: {window.opens_at} to {window.closes_at}"
            for window in chinese_windows
        )
        for programme in chinese_programmes:
            programme.windows = list(chinese_windows)
            programme.deadline_text = (
                f"Fudan's official {chinese_year} Chinese-taught postgraduate "
                f"admissions brochure publishes {chinese_evidence}."
            )
            programme.parse_status = "parsed"
        programmes = sorted(
            [*english_programmes, *chinese_programmes], key=lambda item: item.id
        )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def catalog_page_url(page: int) -> str:
    if page == 1:
        return CATALOG_URL
    return f"https://iso.fudan.edu.cn/isoenglish/EnglishwTaughtProgram/list{page}.htm"


def _page_count(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    value = soup.select_one(".all_pages")
    if value is None:
        return 1
    text = _normalise(value.get_text(" ", strip=True))
    return int(text) if text.isdigit() else 1


def _catalogue_programmes(html: str) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    programmes = []
    for link in soup.select(".news_title a[href][title]"):
        title = _normalise(link.get("title"))
        if not _is_master_title(title):
            continue
        source_url = urljoin(CATALOG_URL, str(link.get("href", "")))
        if not _is_official_page(source_url):
            continue
        programmes.append(
            DiscoveredProgramme(
                id=f"fudan-{_slug(title)}",
                name=title,
                degree_type=_degree_type(title),
                faculty="Fudan University",
                department="",
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    "Programme found in Fudan International Students Office's "
                    "official English-taught programme index."
                ),
                parse_status="no-deadline",
                retrieval_method=(
                    "official-iso-programme-index-and-admissions-brochure"
                ),
                evidence_quality="official-full-text",
            )
        )
    return programmes


def _latest_admissions_page(html: str) -> tuple[int, str]:
    soup = BeautifulSoup(html, "html.parser")
    candidates = []
    for link in soup.select("a[href][title]"):
        match = _ADMISSIONS_TITLE_RE.search(_normalise(link.get("title")))
        if match is None:
            continue
        page_url = urljoin(GRADUATE_LIST_URL, str(link.get("href", "")))
        if _is_official_page(page_url):
            candidates.append((int(match.group("year")), page_url))
    if not candidates:
        raise ValueError(
            "Fudan graduate list did not contain an English-taught admissions page"
        )
    return max(candidates, key=lambda item: item[0])


def _english_catalogue_page(html: str, year: int) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.select("a[href][title]"):
        match = _ENGLISH_CATALOG_TITLE_RE.search(_normalise(link.get("title")))
        url = urljoin(GRADUATE_LIST_URL, str(link["href"]))
        if match and int(match["year"]) == year and _is_official_page(url):
            return url
    return None


def _latest_chinese_sources(html: str) -> tuple[int, str, str]:
    soup = BeautifulSoup(html, "html.parser")
    catalogues: dict[int, str] = {}
    admissions: dict[int, str] = {}
    for link in soup.select("a[href][title]"):
        title = _normalise(link.get("title"))
        source_url = urljoin(CHINESE_CATALOG_LIST_URL, str(link.get("href", "")))
        catalog_match = _CHINESE_CATALOG_TITLE_RE.search(title)
        if catalog_match and _is_official_page(source_url):
            catalogues[int(catalog_match.group("year"))] = source_url
        admissions_match = _CHINESE_ADMISSIONS_TITLE_RE.search(title)
        if admissions_match and _is_official_page(source_url):
            admissions[int(admissions_match.group("year"))] = source_url
    years = sorted(set(catalogues) & set(admissions))
    if not years:
        raise ValueError(
            "Fudan Chinese-taught list did not contain matching current catalogue "
            "and admissions sources"
        )
    year = years[-1]
    return year, catalogues[year], admissions[year]


def _catalogue_pdf_url(html: str, title_pattern: re.Pattern[str], year: int) -> str:
    soup = BeautifulSoup(html, "html.parser")
    matches = set()
    for player in soup.select(".wp_pdf_player[pdfsrc]"):
        match = title_pattern.search(_normalise(player.get("sudyfile-attr")))
        url = urljoin(CATALOG_URL, str(player["pdfsrc"]))
        if match and int(match["year"]) == year and _is_official_pdf(url):
            matches.add(url)
    if len(matches) != 1:
        raise ValueError(
            "Fudan catalogue article did not identify one current masters PDF"
        )
    return matches.pop()


def _fetch_pdf_table(url: str) -> tuple[str, PdfRows]:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=30,
        max_bytes=4_000_000,
        accept="application/pdf,*/*;q=0.8",
    )
    if not _is_official_pdf(page.final_url) or not page.raw_bytes.startswith(b"%PDF-"):
        raise ValueError("Fudan catalogue did not return its official PDF")
    with pdfplumber.open(BytesIO(page.raw_bytes)) as pdf:
        if not 1 <= len(pdf.pages) <= 40:
            raise ValueError(
                "Fudan catalogue PDF page count is outside the expected range"
            )
        heading = (pdf.pages[0].extract_text() or "").splitlines()[:2]
        rows = [
            row
            for pdf_page in pdf.pages
            for table in pdf_page.extract_tables()
            for row in table
            if row and _normalise(row[0]).isdigit()
        ]
    return " ".join(heading), rows


def _numbered_catalogue(
    title: str,
    rows: PdfRows,
    title_pattern: re.Pattern[str],
    year: int,
    minimum_rows: int,
    *,
    columns: int,
) -> PdfRows:
    heading = title_pattern.search(_normalise(title))
    if heading is None or int(heading["year"]) != year:
        raise ValueError("Fudan catalogue PDF has an unexpected title or year")
    if len(rows) < minimum_rows or any(
        len(row) != columns or _normalise(row[0]) != str(index)
        for index, row in enumerate(rows, start=1)
    ):
        raise ValueError("Fudan catalogue PDF has missing or invalid numbered rows")
    return rows


def _english_pdf_programmes(
    rows: PdfRows, source_url: str
) -> list[DiscoveredProgramme]:
    routes: set[tuple[str, str]] = set()
    faculty = major = ""
    for row in rows:
        new_faculty, new_major, programme = map(_normalise, row[1:4])
        faculty = new_faculty or faculty
        major = new_major or major
        if not faculty or not major or not programme:
            raise ValueError(
                "Fudan English catalogue has an unidentifiable programme row"
            )

        if faculty == "School of Journalism" and programme.endswith(
            "(LSE/Sciences Po)"
        ):
            # The joint listing names two separately documented admissions routes.
            routes.update(
                (faculty, title)
                for title in (
                    "Fudan-LSE Double Degree Program in Global Media and Communications",
                    "Fudan-Sciences Po Double Degree Program in Communication and Media",
                )
            )
            continue
        if (
            faculty == "College of Future Information Technology"
            and programme == "Double Degree Program (Turku)"
        ):
            # The faculty describes this as an option for already admitted students.
            continue
        if faculty == "College of Computer Science and Artificial Intelligence":
            if programme == "Big Data and Data Science":
                title = "Electronic Information - Computer Technology: Big Data and Data Science"
            elif programme == "Artificial Intelligence":
                title = "Electronic Information - Artificial Intelligence"
            else:
                title = "Electronic Information - Computer Technology"
        elif faculty in _ENGLISH_DIRECTIONS_ONLY:
            title = re.sub(r"^(?:\([^)]*\)\s*)+", "", major)
        elif new_major or programme.startswith(
            ("Double Degree Program", "LSE-Fudan Double Degree")
        ):
            title = programme
        else:
            continue
        routes.add((faculty, title))

    name_counts = Counter(title for _, title in routes)
    programmes = []
    for faculty, title in routes:
        display_title = f"{title} ({faculty})" if name_counts[title] > 1 else title
        slug = _ENGLISH_LEGACY_SLUGS.get(display_title) or _slug(display_title)
        if (
            display_title
            == "Electronic Information - Computer Technology: Big Data and Data Science"
        ):
            slug = "big-data-data-science-master"
        elif (
            faculty == "College of Future Information Technology"
            and title == "Electronic Information"
        ):
            slug = "master-program-of-electronic-information"
        programmes.append(
            DiscoveredProgramme(
                id=f"fudan-{slug}",
                name=display_title,
                degree_type=_degree_type(title),
                faculty=faculty,
                department="",
                source_url=source_url,
                application_url=source_url,
                windows=[],
                deadline_text="",
                parse_status="no-deadline",
                retrieval_method="official-iso-pdf-catalogue",
                evidence_quality="official-full-text",
            )
        )
    if len({item.id for item in programmes}) != len(programmes):
        raise ValueError("Fudan English-taught PDF generated duplicate programme IDs")
    return programmes


def _chinese_pdf_cells(row: list[str | None]) -> list[str]:
    return ["".join(str(cell or "").split()) for cell in row]


def _chinese_catalogue_programmes(
    value: str,
    *,
    source_url: str,
    expected_year: int,
) -> list[DiscoveredProgramme]:
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Fudan Chinese-taught catalogue did not return XLSX rows"
        ) from exc
    sheets = payload.get("worksheets") if isinstance(payload, dict) else None
    if not isinstance(sheets, list):
        raise ValueError("Fudan Chinese-taught catalogue payload is invalid")
    sheet = next(
        (
            item
            for item in sheets
            if isinstance(item, dict) and "硕士中文招生专业" in str(item.get("name"))
        ),
        None,
    )
    rows = sheet.get("rows") if sheet else None
    if not isinstance(rows, list) or len(rows) < 3:
        raise ValueError("Fudan Chinese-taught catalogue worksheet is empty")
    if str(expected_year) not in _normalise(rows[0][0] if rows[0] else ""):
        raise ValueError("Fudan Chinese-taught catalogue has an unexpected year")

    return _chinese_programmes(rows[2:], source_url=source_url, source_format="XLSX")


def _chinese_programmes(
    rows: list, *, source_url: str, source_format: str
) -> list[DiscoveredProgramme]:
    faculty = ""
    major = ""
    programmes: dict[str, DiscoveredProgramme] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 4:
            continue
        faculty = _normalise(row[1]) or faculty
        major = _normalise(row[2]) or major
        direction = _normalise(row[3])
        match = _CHINESE_DEGREE_RE.match(major)
        if not faculty or match is None or not direction:
            continue
        name = _CHINESE_DEGREE_RE.sub("", major).strip()
        canonical = f"{faculty}|{major}|Chinese"
        digest = hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:12]
        programme_id = f"fudan-cn-master-{digest}"
        programmes.setdefault(
            programme_id,
            DiscoveredProgramme(
                id=programme_id,
                name=f"{name}（中文授课）",
                degree_type=(
                    "Academic Master"
                    if match.group("type") == "学术学位"
                    else "Professional Master"
                ),
                faculty=faculty,
                department="",
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    "Programme found in Fudan's official Chinese-taught "
                    f"international master's {source_format} catalogue."
                ),
                parse_status="no-deadline",
                retrieval_method=f"official-iso-{source_format.lower()}-and-admissions-brochure",
                evidence_quality="official-full-text",
            ),
        )
    return sorted(programmes.values(), key=lambda item: item.id)


def _admissions_pdf_url(
    html: str,
    *,
    expected_year: int,
    taught_label: str,
) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for player in soup.select(".wp_pdf_player[pdfsrc]"):
        title = _normalise(player.get("sudyfile-attr"))
        pdf_url = urljoin(GRADUATE_LIST_URL, str(player.get("pdfsrc", "")))
        title_matches = (
            f"{taught_label} Postgraduate Programs" in title
            or f"Postgraduate Admission Information for {taught_label} Programs"
            in title
        )
        if taught_label == "Chinese-taught":
            title_matches = title_matches or "中文授课" in title
        if str(expected_year) in title and title_matches and _is_official_pdf(pdf_url):
            return pdf_url
    raise ValueError(
        f"Fudan admissions page did not link its current {taught_label} brochure"
    )


def _application_windows(
    text: str,
    *,
    intake_year: int,
    source_url: str,
) -> list[DiscoveredWindow]:
    normalised = _normalise(text)
    events = [
        (
            match.group("phase").title()
            if match.group("phase")
            else ("One" if match.group("round") == "1" else "Two"),
            _date_from_match(match, "s"),
            _date_from_match(match, "e"),
        )
        for match in _PHASE_RE.finditer(normalised)
    ]
    events.extend(
        (
            "One" if match.group("phase") == "一" else "Two",
            _numeric_date_from_match(match, "s"),
            _numeric_date_from_match(match, "e"),
        )
        for match in _CHINESE_PHASE_RE.finditer(normalised)
    )
    phases = {phase for phase, _, _ in events}
    if phases != {"One", "Two"} or len(events) != 2:
        raise ValueError(
            "Fudan admissions brochure did not contain two exact application phases"
        )
    windows = []
    previous_close = ""
    for phase, opens_at, closes_at in sorted(events):
        if opens_at > closes_at or opens_at <= previous_close:
            raise ValueError(
                "Fudan admissions brochure has inconsistent application rounds"
            )
        previous_close = closes_at
        windows.append(
            DiscoveredWindow(
                round=f"Phase {phase}",
                intake=f"Autumn {intake_year}",
                opens_at=opens_at,
                closes_at=closes_at,
                applicant_categories=["international-students"],
                source_url=source_url,
            )
        )
    if max(int(window.closes_at[:4]) for window in windows) != intake_year:
        raise ValueError(
            "Fudan admissions brochure dates did not match its published intake year"
        )
    return windows


def _window_summary(windows: list[DiscoveredWindow]) -> str:
    return "; ".join(f"{w.round}: {w.opens_at} to {w.closes_at}" for w in windows)


def _date_from_match(match: re.Match[str], prefix: str) -> str:
    return date(
        int(match.group(f"{prefix}y")),
        _MONTHS[match.group(f"{prefix}m").lower()],
        int(match.group(f"{prefix}d")),
    ).isoformat()


def _numeric_date_from_match(match: re.Match[str], prefix: str) -> str:
    return date(
        int(match.group(f"{prefix}y")),
        int(match.group(f"{prefix}m")),
        int(match.group(f"{prefix}d")),
    ).isoformat()


def _is_master_title(title: str) -> bool:
    lowered = title.lower()
    excluded = ("doctoral", "phd", "bachelor", "undergraduate", "mbbs")
    if any(value in lowered for value in excluded):
        return False
    return any(value in lowered for value in ("master", "mba", "ll.m", "double degree"))


def _degree_type(title: str) -> str:
    lowered = title.lower()
    if "ll.m" in lowered:
        return "LLM"
    if "mba" in lowered:
        return "MBA"
    return "Master"


def _is_official_page(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == "https" and parsed.hostname == "iso.fudan.edu.cn"


def _is_official_pdf(value: str) -> bool:
    return _is_official_page(value) and urlparse(value).path.lower().endswith(".pdf")


def _is_official_xlsx(value: str) -> bool:
    return _is_official_page(value) and urlparse(value).path.lower().endswith(".xlsx")


def _slug(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore")
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.decode().lower()).strip("-")


def _normalise(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("\xa0", " ")).strip()
