from __future__ import annotations

import json
import re
from datetime import date, datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = "https://studyathit.hit.edu.cn/18359/list.htm"
APPLICATION_URL = "https://apply.hit.edu.cn/"
CHINESE_GUIDE_URL = "https://cie.hit.edu.cn/18284/list.htm"
_LEGACY_APPLICATION_URL = "https://hit.at0086.cn/student"
_CATALOGUE_LABELS = {
    "Master's Degree Programs (Chinese-taught)-Major List.xlsx": "Chinese",
    "Master's Degree Programs (English-taught)-Major List.xlsx": "English",
}
_COMBINED_LABEL = re.compile(r"(20\d{2})\s*master\s+major\s+list\.xlsx", re.I)
_LANGUAGE_LABELS = {
    "chinese": ("Chinese",),
    "english": ("English",),
    "chinese/english": ("Chinese", "English"),
}
_MAJOR_ID_ALIASES = {
    # The 2027 workbook revises the English wording of 公共管理学.
    ("School of Management", "Public Administration"): "public-management",
}
_EN_DATE = r"([A-Z][a-z]+ \d{1,2})(?:\s*(?:st|nd|rd|th))?\s*,\s*(20\d{2})"
_ZH_DATE = r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"
_PERIOD_LABELS = (
    (
        "Self-financed Application",
        "自费项目",
        "Self-financed application",
        "international-students",
    ),
    (
        "HIT International Students Scholarship",
        "哈尔滨工业大学国际学生奖学金项目",
        "HIT International Students Scholarship",
        "international-students",
    ),
    (
        "Chinese Government Scholarship",
        "中国政府奖学金项目",
        "Chinese Government Scholarship Type B",
        "chinese-government-scholarship",
    ),
)


class HITAdapter:
    university_id = "harbin-institute-of-technology"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, CHINESE_GUIDE_URL)
    retrieval_method = "official-international-master-xlsx-catalogues"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "hit-international-master-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 50,
        minimum_expected_majors: int = 35,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.minimum_expected_majors = minimum_expected_majors

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        page = BeautifulSoup(fetcher(CATALOG_URL), "html.parser")
        sources, year = _catalogue_sources(page)
        programmes = {
            programme.id: programme
            for source_url, language in sources
            for programme in _xlsx_programmes(
                fetcher(source_url), source_url=source_url, language=language, year=year
            )
        }
        rows = sorted(programmes.values(), key=lambda item: item.name.casefold())
        major_count = len({row.id.rsplit("-", 1)[0] for row in rows})
        if year is not None and major_count < self.minimum_expected_majors:
            raise ValueError(
                f"HIT catalogue contained {major_count} master's majors; "
                f"expected at least {self.minimum_expected_majors}"
            )
        if len(rows) < self.minimum_expected_programmes:
            raise ValueError(
                f"HIT catalogues contained {len(rows)} master's routes; "
                f"expected at least {self.minimum_expected_programmes}"
            )
        catalog = DiscoveredCatalog(application_opens_at=None, programmes=rows)
        if year is not None:
            _add_admissions_periods(catalog, fetcher, page, year)
        return catalog


def _catalogue_sources(
    page: BeautifulSoup,
) -> tuple[list[tuple[str, str | None]], int | None]:
    sources: dict[str, str] = {}
    combined: set[tuple[int, str]] = set()
    for link in page.select("a[href]"):
        label = normalise(link.get_text(" ", strip=True))
        source_url = urljoin(CATALOG_URL, str(link.get("href", "")))
        if not _is_official_xlsx(source_url):
            continue
        if match := _COMBINED_LABEL.fullmatch(label):
            combined.add((int(match[1]), source_url))
        elif language := _CATALOGUE_LABELS.get(label):
            sources[language] = source_url
    if combined:
        latest_year = max(year for year, _ in combined)
        urls = {url for year, url in combined if year == latest_year}
        if len(urls) != 1:
            raise ValueError("HIT master page listed multiple workbooks for one intake")
        return [(urls.pop(), None)], latest_year
    if set(sources) != {"Chinese", "English"}:
        raise ValueError("HIT master page did not expose an official master's XLSX")
    return sorted((url, language) for language, url in sources.items()), None


def _xlsx_programmes(
    value: str,
    *,
    source_url: str,
    language: str | None,
    year: int | None,
) -> list[DiscoveredProgramme]:
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("HIT catalogue did not return XLSX rows") from exc
    worksheets = payload.get("worksheets") if isinstance(payload, dict) else None
    if not isinstance(worksheets, list) or not worksheets:
        raise ValueError("HIT XLSX payload did not contain worksheets")
    rows = worksheets[0].get("rows") if isinstance(worksheets[0], dict) else None
    if (
        not isinstance(rows, list)
        or len(rows) < 3
        or not isinstance(rows[0], list)
        or not rows[0]
        or _english_label(rows[0][0]).replace("’", "'") != "Master's Degree Programs"
        or not isinstance(rows[1], list)
        or tuple(_english_label(cell) for cell in rows[1][1:4])
        != ("School", "Major", "Teaching Language")
    ):
        raise ValueError("HIT XLSX catalogue lacked the expected master's columns")

    faculty = ""
    programmes = []
    for row in rows[2:]:
        if not isinstance(row, list) or len(row) < 4:
            continue
        faculty = _english_label(row[1]) or faculty
        name = _english_label(row[2])
        if not faculty or not name:
            continue
        taught_in = _english_label(row[3]).casefold()
        if language is not None:
            languages = (language,) if language.casefold() in taught_in else ()
        else:
            languages = _LANGUAGE_LABELS.get(taught_in)
            if languages is None:
                raise ValueError(f"HIT XLSX did not specify the language for {name}")
        for teaching_language in languages:
            language_label = f"{teaching_language}-taught"
            major_id = _MAJOR_ID_ALIASES.get((faculty, name), slug(name))
            programmes.append(
                DiscoveredProgramme(
                    id=f"hit-{slug(faculty)}-{major_id}-{teaching_language.lower()}",
                    name=f"{name} ({language_label})",
                    degree_type="Master",
                    faculty=faculty,
                    department=faculty,
                    source_url=source_url,
                    application_url=(
                        APPLICATION_URL if year is not None else _LEGACY_APPLICATION_URL
                    ),
                    windows=[],
                    deadline_text=(
                        f"Programme is listed in HIT's official international master's "
                        f"workbook with a {language_label} route. Official funding "
                        "periods are tracked at the international master's group level."
                    ),
                    parse_status="no-deadline",
                    retrieval_method=HITAdapter.retrieval_method,
                    evidence_quality="official-full-text",
                    available_intakes=[f"{year} intake"] if year is not None else [],
                )
            )
    return programmes


def _add_admissions_periods(
    catalog: DiscoveredCatalog, fetcher: Fetcher, page: BeautifulSoup, year: int
) -> None:
    try:
        chinese_page = BeautifulSoup(fetcher(CHINESE_GUIDE_URL), "html.parser")
    except FetchFailure:
        catalog.warnings.append(
            {
                "reason": "application-period-cross-check-unavailable",
                "sourceUrl": CHINESE_GUIDE_URL,
            }
        )
        return

    english = normalise(page.get_text(" ", strip=True))
    chinese = re.sub(r"\s+", "", chinese_page.get_text(" ", strip=True))
    windows = []
    for english_label, chinese_label, round_name, category in _PERIOD_LABELS:
        english_period = _application_period(english, english_label, _EN_DATE, year)
        chinese_period = _application_period(chinese, chinese_label, _ZH_DATE, year)
        if english_period is None or english_period != chinese_period:
            catalog.warnings.append(
                {
                    "reason": (
                        "application-period-source-conflict"
                        if english_period and chinese_period
                        else "application-period-not-confirmed"
                    ),
                    "round": round_name,
                    "sourceUrl": CATALOG_URL,
                    "period": english_period,
                    "comparisonSourceUrl": CHINESE_GUIDE_URL,
                    "comparisonPeriod": chinese_period,
                }
            )
            continue
        opens_at, closes_at = english_period
        if category == "chinese-government-scholarship" and not _matches_type_b(
            page, closes_at
        ):
            catalog.warnings.append(
                {
                    "reason": "type-b-deadline-not-confirmed",
                    "round": round_name,
                    "sourceUrl": CATALOG_URL,
                }
            )
            continue
        windows.append(
            DiscoveredWindow(
                round=round_name,
                applicant_categories=[category],
                opens_at=opens_at,
                closes_at=closes_at,
                intake=f"{year} intake",
                source_url=CATALOG_URL,
                opens_at_basis="official",
            )
        )

    if windows:
        catalog.programmes.append(
            DiscoveredProgramme(
                id="hit-international-master-programmes",
                name="Master's degree programmes",
                degree_type="Master",
                faculty="College of International Education",
                department="College of International Education",
                source_url=CATALOG_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=(
                    f"HIT's English and Chinese guides agree on these exact {year} "
                    "international master's application periods by funding route. "
                    "CSC Type A deadlines are set by the home country's dispatch authority."
                ),
                parse_status="parsed",
                retrieval_method="official-international-master-guides",
                evidence_quality="official-full-text",
            )
        )


def _matches_type_b(page: BeautifulSoup, closes_at: str) -> bool:
    # Only the university channel has a fixed CSC deadline. Type A is local.
    dates = set()
    for row in page.select("tr"):
        text = normalise(row.get_text(" ", strip=True))
        match = re.fullmatch(rf"Type B\s+{_EN_DATE}", text, re.I)
        if match:
            day = datetime.strptime(f"{match[1]} {match[2]}", "%B %d %Y").date()
            dates.add(day.isoformat())
    return dates == {closes_at}


def _application_period(
    text: str, label: str, date_pattern: str, year: int
) -> tuple[str, str] | None:
    periods = set()
    for match in re.finditer(
        rf"{re.escape(label)}\s*[:：]\s*{date_pattern}\s*[-–—]\s*{date_pattern}",
        text,
        re.I,
    ):
        try:
            if date_pattern == _EN_DATE:
                opens = datetime.strptime(f"{match[1]} {match[2]}", "%B %d %Y").date()
                closes = datetime.strptime(f"{match[3]} {match[4]}", "%B %d %Y").date()
            else:
                opens = date(int(match[1]), int(match[2]), int(match[3]))
                closes = date(int(match[4]), int(match[5]), int(match[6]))
        except ValueError:
            continue
        if closes.year == year and date(year - 1, 1, 1) <= opens <= closes:
            periods.add((opens.isoformat(), closes.isoformat()))
    return periods.pop() if len(periods) == 1 else None


def _english_label(value: object) -> str:
    lines = [normalise(line) for line in str(value or "").splitlines()]
    return next((line for line in reversed(lines) if line), "")


def _is_official_xlsx(url: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.scheme == "https"
        and parsed.hostname is not None
        and parsed.hostname.endswith(".hit.edu.cn")
        and parsed.path.casefold().endswith(".xlsx")
    )
