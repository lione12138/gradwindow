from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup, Tag

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

GUIDE_URL = "https://admissions.xmu.edu.cn/Admissions/Master_s_Students.htm"
CHINESE_CATALOG_URL = (
    "https://admissions.xmu.edu.cn/Programs/Chinese_Medium_Master_s.htm"
)
ENGLISH_CATALOG_URL = (
    "https://admissions.xmu.edu.cn/Programs/English_Medium_Master_s.htm"
)
APPLICATION_URL = "http://application.xmu.edu.cn/"

_CODE_RE = re.compile(r"[0-9][0-9A-Z]{5}")
_CSC = "Chinese Government Scholarships"
_CATEGORIES = {
    _CSC,
    "Fujian Provincial Government Scholarship",
    "Sustainable Coastal Development Scholarship of Xiamen University",
    "Xiamen University Scholarship for New Students",
    "Self-funded",
}
_EXCLUSION = (
    "NOT applicable to Type A CSC scholarships and "
    "International Chinese Language Teachers Scholarship"
)


class XiamenAdapter:
    university_id = "xiamen-university"
    catalog_url = CHINESE_CATALOG_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_URL, CHINESE_CATALOG_URL, ENGLISH_CATALOG_URL)
    retrieval_method = "official-international-master-catalogue-html"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "xiamen-international-master-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 174,
        maximum_expected_programmes: int = 210,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        year, windows = _application_windows(fetcher(GUIDE_URL))
        programmes = []
        for language, url in (
            ("Chinese", CHINESE_CATALOG_URL),
            ("English", ENGLISH_CATALOG_URL),
        ):
            entries = _programmes(fetcher(url), url, language, year)
            # The 2027 catalogues enumerate 158 Chinese and 16 English routes.
            # An increase in one language must not mask a truncated second table.
            minimum = 158 if language == "Chinese" else 16
            if self.minimum_expected_programmes >= 174 and len(entries) < minimum:
                raise ValueError(f"Xiamen {language} catalogue is incomplete")
            programmes.extend(entries)
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"Xiamen catalogues contained {len(programmes)} master's "
                f"programmes; expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )

        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International master's admissions",
                degree_type="Master",
                faculty="Admissions Office",
                department="",
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=(
                    f"Xiamen University {year} online application timeline. "
                    f"{_EXCLUSION}."
                ),
                parse_status="parsed",
                retrieval_method="official-international-master-guide-html",
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=windows[0].opens_at, programmes=programmes
        )


def _rows(table: Tag, width: int) -> list[list[str]]:
    # Both the catalogue and the timeline merge each column independently.
    cells = [""] * width
    until = [0] * width
    rows = []
    for index, row in enumerate(table.select("tr")):
        columns = [i for i, end in enumerate(until) if end <= index]
        values = row.select("th,td")
        if len(columns) != len(values):
            raise ValueError("Xiamen table has an unexpected column or row span")
        for column, cell in zip(columns, values, strict=True):
            span = int(str(cell.get("rowspan", 1)))
            if span < 1 or cell.get("colspan", "1") != "1":
                raise ValueError("Xiamen table has invalid spans")
            cells[column] = normalise(cell.get_text(" ", strip=True))
            until[column] = index + span
        rows.append(cells.copy())
    if len(rows) < 2 or max(until) > len(rows):
        raise ValueError("Xiamen table is incomplete")
    return rows


def _programmes(
    html: str, source_url: str, language: str, year: int
) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    title = f"{year} XMU {language}-Medium Master's Programs"
    table = soup.select_one("table")
    if table is None or title not in normalise(soup.get_text(" ", strip=True)):
        raise ValueError(f"Xiamen {language} catalogue title or year changed")
    header, *rows = _rows(table, 11)
    if header[4:8] != [
        "Departments",
        "Code",
        "Programs/Majors",
        "Medium of Instructions",
    ]:
        raise ValueError("Xiamen catalogue columns changed")
    programmes = []
    for index, row in enumerate(rows, 1):
        number, campus, degree, school, department, code, raw_name, medium = row[:8]
        name = normalise(raw_name.partition("*")[0])
        if (
            number != str(index)
            or degree != "Master"
            or medium != language
            or not all([campus, school, department, name])
            or not _CODE_RE.fullmatch(code)
        ):
            raise ValueError(f"Xiamen {language} catalogue has an invalid row {index}")
        key = slug(" ".join(dict.fromkeys([campus, school, department, language])))
        programmes.append(
            DiscoveredProgramme(
                id=f"xiamen-{key}-{code.lower()}-{slug(name)}",
                name=f"{name} ({language}-medium)",
                degree_type="Master",
                faculty=school,
                department=f"{department} ({campus})",
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    f"Xiamen University's {year} {language}-medium master's catalogue "
                    f"lists {code} at {campus}. Funding routes are tracked separately "
                    "at admissions group level."
                ),
                parse_status="no-deadline",
                retrieval_method=XiamenAdapter.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
    if len({item.id for item in programmes}) != len(programmes):
        raise ValueError("Xiamen catalogue contains duplicate programme IDs")
    return programmes


def _application_windows(html: str) -> tuple[int, list[DiscoveredWindow]]:
    soup = BeautifulSoup(html, "html.parser")
    text = normalise(soup.get_text(" ", strip=True))
    title = re.search(
        r"(20\d{2}) Admission Guide of Xiamen University for Master's Programs", text
    )
    table = soup.select_one("table")
    if (
        not title
        or not table
        or _EXCLUSION not in text
        or "Application Timeline" not in text
    ):
        raise ValueError("Xiamen master's guide has an ambiguous timeline or scope")
    year = int(title[1])
    header, *rows = _rows(table, 3)
    if (
        header != ["Start Time", "Deadline", "Scholarship Category"]
        or len(rows) != len(_CATEGORIES)
        or {row[2] for row in rows} != _CATEGORIES
        or len({row[0] for row in rows}) != 1
    ):
        raise ValueError("Xiamen application timeline categories or dates changed")
    windows = []
    for start, end, category in rows:
        try:
            opens, closes = (
                datetime.strptime(value.replace(".", ""), "%b %d, %Y").date()
                for value in (start, end)
            )
        except ValueError as exc:
            raise ValueError("Xiamen timeline is missing an exact date") from exc
        if closes.year != year or opens.year < year - 1 or opens > closes:
            raise ValueError("Xiamen timeline conflicts with the intake year")
        csc = category == _CSC
        windows.append(
            DiscoveredWindow(
                round=f"{category} (excluding Type A)" if csc else category,
                applicant_categories=[
                    "chinese-government-scholarship"
                    if csc
                    else "international-students"
                ],
                opens_at=opens.isoformat(),
                closes_at=closes.isoformat(),
                intake=f"Autumn {year}",
                source_url=GUIDE_URL,
                opens_at_basis="official",
            )
        )
    return year, windows
