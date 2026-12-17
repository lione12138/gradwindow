from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime

from bs4 import BeautifulSoup, Tag

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

GUIDE_URL = "https://is.buaa.edu.cn/en/lxsq/yjs/ssyjs.htm"
APPLICATION_URL = "http://admission.buaa.edu.cn/"

_HANGZHOU = "Hangzhou International Campus"
_INSTITUTE = "Hangzhou International Innovation Institute"
_LANGUAGES = {
    "●": "Chinese",
    "▲": "English",
    "◆": "French",
    "☐": "German",
    "△": "Russian",
}
_CJK = re.compile(r"[\u3400-\u9fff]")
_DATE = r"([A-Za-z]+ \d{1,2}, 20\d{2})\b"


class BeihangAdapter:
    university_id = "beihang-university"
    catalog_url = GUIDE_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_URL,)
    retrieval_method = "official-international-master-admission-guide"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "beihang-international-master-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 73,
        maximum_expected_programmes: int = 85,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        soup = BeautifulSoup(fetcher(GUIDE_URL), "html.parser")
        text = normalise(soup.get_text(" ", strip=True))
        opens, closes = _application_window(text)
        year = closes.year
        for marker, language in _LANGUAGES.items():
            if not re.search(
                rf"{marker}\s*[\u3400-\u9fff]+\s*Taught in {language}\b", text
            ):
                raise ValueError("Beihang teaching-language legend has changed")
        programmes = _programmes(soup, year)
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"Beihang catalogue contained {len(programmes)} master's "
                f"programmes; expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International master's admissions",
                degree_type="Master",
                faculty="International School",
                department="",
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=[
                    DiscoveredWindow(
                        round="International master's admissions",
                        applicant_categories=["international-students"],
                        opens_at=opens.isoformat(),
                        closes_at=closes.isoformat(),
                        intake=f"Autumn {year}",
                        source_url=GUIDE_URL,
                        opens_at_basis="official",
                    )
                ],
                deadline_text=(
                    f"Beihang's {year} international master's guide lists a general "
                    f"application period from {opens} to {closes}. Scholarship "
                    "deadlines are separate."
                ),
                parse_status="parsed",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=opens.isoformat(), programmes=programmes
        )


def _application_window(text: str) -> tuple[date, date]:
    years = set(
        re.findall(r"(20\d{2}) Master Program for International Students", text)
    )
    schedule = text.partition("Schedule")[2].partition("Registration Date:")[0]
    registration = re.findall(r"Registration Date: September, (20\d{2})\b", text)
    start = "Online Application Start Date:"
    end = "Application Deadline:"
    if (
        len(years) != 1
        or len(registration) != 1
        or registration[0] not in years
        or schedule.count(start) != 1
        or schedule.count(end) != 1
    ):
        raise ValueError("Beihang master's guide has an ambiguous schedule or year")
    period = re.search(rf"{start} {_DATE}.*?{end} {_DATE}", schedule)
    if not period:
        raise ValueError("Beihang guide did not expose one exact application period")
    opens, closes = (
        datetime.strptime(value, "%B %d, %Y").date() for value in period.groups()
    )
    if (
        closes.year != int(registration[0])
        or opens > closes
        or opens.year < closes.year - 1
        or closes.month > 9
    ):
        raise ValueError("Beihang master's dates conflict with the intake year")
    return opens, closes


def _programmes(soup: BeautifulSoup, year: int) -> list[DiscoveredProgramme]:
    # The HTML guide carries the same majors as the research-directions PDF.
    # Use the guide alone so a cached PDF can never be paired with a new intake.
    tables = soup.select("table")
    if len(tables) != 3:
        raise ValueError("Beihang guide must include all three master's tables")
    main, hangzhou, platforms = tables
    caption = hangzhou.find_previous("p")
    if not caption or _HANGZHOU not in caption.get_text(" ", strip=True):
        raise ValueError("Beihang guide is missing its Hangzhou campus heading")
    if "School 学院 Major 专业" not in normalise(main.get_text(" ", strip=True)):
        raise ValueError("Beihang guide is missing the school and major columns")

    # An English title can have different teaching languages and admissions
    # units. Keep each school/major pair stable if another school adds or drops it.
    programmes = []
    for campus, entries in (
        ("Beijing", _school_majors(main)),
        (_HANGZHOU, _school_majors(hangzhou)),
        (_HANGZHOU, _institute_majors(platforms)),
    ):
        before = len(programmes)
        for school, name, languages in entries:
            programmes.append(
                DiscoveredProgramme(
                    id=f"beihang-{slug(school)}-{slug(name)}-master",
                    name=name,
                    degree_type="Master",
                    faculty=campus,
                    department=school,
                    source_url=GUIDE_URL,
                    application_url=APPLICATION_URL,
                    windows=[],
                    deadline_text=(
                        f"Beihang's {year} international master's guide lists "
                        f"{name} at {school}. Teaching languages: {languages}. "
                        "General dates are tracked once at programme-group scope."
                    ),
                    parse_status="no-deadline",
                    retrieval_method=BeihangAdapter.retrieval_method,
                    evidence_quality="official-full-text",
                )
            )
        if len(programmes) == before:
            raise ValueError("Beihang master's table is empty")
    if len({item.id for item in programmes}) != len(programmes):
        raise ValueError("Beihang catalogue contains duplicate school and major IDs")
    return programmes


def _school_majors(table: Tag) -> Iterator[tuple[str, str, str]]:
    remaining = 0
    school = ""
    for row in table.select("tr"):
        cells = row.select("th,td")
        if not remaining:
            if len(cells) == 1 and cells[0].get("colspan") == "2":
                continue
            if len(cells) != 2:
                raise ValueError("Beihang master's row lacks a school or major")
            if normalise(cells[0].get_text(" ", strip=True)) == "School 学院":
                continue
            school = _english_title(cells[0].get_text())
            remaining = int(str(cells[0].get("rowspan", 1)))
        elif len(cells) != 1:
            raise ValueError("Beihang school row span overlaps the next school")
        # Inline spans can split words, and markers can follow the Chinese title.
        value = cells[-1].get_text()
        yield school, _english_title(value), _languages(value)
        remaining -= 1
    if remaining:
        raise ValueError("Beihang school row span extends beyond the table")


def _institute_majors(table: Tag) -> Iterator[tuple[str, str, str]]:
    # One merged major cell applies to all platforms. The platforms are not
    # independent programmes and must not be multiplied by the major count.
    rows = table.select("tr")
    if (
        len(rows) < 3
        or _INSTITUTE not in rows[0].get_text(" ", strip=True)
        or normalise(rows[1].get_text(" ", strip=True)) != "Platform 平台 Major 专业"
    ):
        raise ValueError("Beihang institute table has unexpected headers")
    cells = rows[2].select("td")
    if len(cells) != 2 or int(str(cells[1].get("rowspan", 1))) != len(rows) - 2:
        raise ValueError("Beihang institute has an incomplete shared major column")
    lines = [
        normalise(p.get_text()) for p in cells[1].select("p") if p.get_text(strip=True)
    ]
    if len(lines) % 2:
        raise ValueError("Beihang institute major has no bilingual counterpart")
    for index in range(0, len(lines), 2):
        chinese, english = lines[index : index + 2]
        if not _CJK.search(chinese) or _CJK.search(english):
            raise ValueError("Beihang institute major has unexpected language order")
        yield _INSTITUTE, _english_title(english), _languages(chinese)


def _english_title(value: str) -> str:
    title = _CJK.split(value, maxsplit=1)[0]
    for marker in _LANGUAGES:
        title = title.replace(marker, " ")
    title = normalise(title)
    if not slug(title) or "http" in title:
        raise ValueError("Beihang guide has an invalid English title")
    return title


def _languages(value: str) -> str:
    languages = [name for marker, name in _LANGUAGES.items() if marker in value]
    if not languages:
        raise ValueError("Beihang major has no teaching language marker")
    return ", ".join(languages)
