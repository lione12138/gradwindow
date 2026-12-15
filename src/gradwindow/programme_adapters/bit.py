from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime

from bs4 import BeautifulSoup, Tag

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

GUIDE_URL = "https://isc.bit.edu.cn/aboutbit/faq/b163461.htm"
CATALOG_URL = GUIDE_URL
APPLICATION_URL = "http://apply.isc.bit.edu.cn/"
_ADMISSION_YEAR = re.compile(
    r"(20\d{2}) International Students Admission Book Graduate Programs"
)
_CATALOGUE_TITLE = re.compile(r"(20\d{2}) Graduate Programs for International Students")
_CAMPUSES = {"School": "Beijing Campus", "Domain": "Zhuhai Campus"}
_LANGUAGES = {
    "CH": "Chinese-taught",
    "EN": "English-taught",
    "CH/EN": "Chinese and English",
}
_DATE = r"([A-Z][a-z]+\s+\d{1,2})\s*(?:st|nd|rd|th)?\s*,\s*(20\d{2})"
_PERIOD = rf"{_DATE}\s+to\s+{_DATE}"
_APPLICATION = re.compile(rf"Application Period:\s*{_PERIOD}", re.I)
_SCHOLARSHIP = re.compile(
    rf"{_PERIOD}\s*\(For CSC applicants,\s*(first|second) round\)", re.I
)


@dataclass(frozen=True, slots=True)
class GuidePayload:
    entries: tuple[tuple[str, str], ...]


GuideFetcher = Callable[[str], GuidePayload]


@dataclass(frozen=True, slots=True)
class _Offering:
    campus: str
    name: str
    school: str
    language: str = ""


class BITAdapter:
    university_id = "beijing-institute-of-technology"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_URL,)
    retrieval_method = "official-international-graduate-admission-guide"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "bit-international-graduate-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 35,
        maximum_expected_programmes: int = 55,
        guide_fetcher: GuideFetcher | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.guide_fetcher = guide_fetcher

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        soup = BeautifulSoup(fetcher(GUIDE_URL), "html.parser")
        text = normalise(soup.get_text(" ", strip=True))
        windows = _application_windows(text)
        year = int(windows[0].closes_at[:4])
        if self.guide_fetcher is not None:
            # Older callers can still supply a separately decoded admission book.
            offerings = [
                _Offering(campus, name, campus)
                for campus, name in self.guide_fetcher(CATALOG_URL).entries
            ]
        else:
            if set(_ADMISSION_YEAR.findall(text)) != {str(year)}:
                raise ValueError("BIT admission guide and application years differ")
            offerings = _catalogue_offerings(soup, year)
        programmes = _programmes(offerings, year)
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"BIT admission book contained {len(programmes)} master's "
                f"programmes; expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International graduate admissions",
                degree_type="Master/Doctoral",
                faculty="Office of International Students",
                department="Office of International Students",
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=(
                    f"BIT's official {year} graduate guide lists the general "
                    "application period for international students. University "
                    "Program (Type B) dates apply only to CSC applicants. Campus "
                    "scholarships have separate requirements and deadlines."
                ),
                parse_status="parsed",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=windows[0].opens_at, programmes=programmes
        )


def _catalogue_offerings(soup: BeautifulSoup, year: int) -> list[_Offering]:
    offerings = []
    campuses = set()
    for table in soup.select("table"):
        rows = table.select("tr")
        if not rows:
            continue
        headers = [
            normalise(cell.get_text(" ", strip=True))
            for cell in rows[0].select("th,td")
        ]
        if len(headers) != 4 or headers[0] not in _CAMPUSES:
            continue
        if (
            headers[1] != "Major"
            or headers[2].replace(" ", "") != "Master/Ph.D."
            or headers[3] != "Language"
        ):
            raise ValueError("BIT graduate table has unexpected columns")
        campus = _CAMPUSES[headers[0]]
        captions = [
            normalise(node.get_text(" ", strip=True))
            for node in table.find_all_previous("p", limit=2)
        ]
        if len(captions) != 2 or captions[0] != f"({campus})" or campus in campuses:
            raise ValueError("BIT graduate table has an invalid or duplicate campus")
        title = _CATALOGUE_TITLE.fullmatch(captions[1])
        if not title or int(title[1]) != year:
            raise ValueError("BIT campus catalogue year does not match its guide")
        for school, name, degree, language in _table_rows(rows[1:]):
            if degree == "Ph.D.":
                continue
            if degree not in {"Master", "Master Ph.D."} or language not in _LANGUAGES:
                raise ValueError(
                    f"BIT graduate table has ambiguous degree or language for {name}"
                )
            campuses.add(campus)
            offerings.append(_Offering(campus, name, school, _LANGUAGES[language]))
    if campuses != set(_CAMPUSES.values()):
        raise ValueError("BIT guide must include both campuses' master's catalogues")
    return offerings


def _table_rows(rows: list[Tag]) -> Iterator[tuple[str, str, str, str]]:
    # BIT merges each column independently, even when a doctoral row has a
    # different teaching language from the master's row for the same major.
    columns = [""] * 4
    occupied_until = [0] * 4
    for index, row in enumerate(rows):
        available = [i for i, end in enumerate(occupied_until) if end <= index]
        cells = row.select("th,td")
        if len(cells) != len(available):
            raise ValueError("BIT graduate table has an incomplete row")
        for column, cell in zip(available, cells, strict=True):
            span = int(str(cell.get("rowspan", 1)))
            value = normalise(cell.get_text(" ", strip=True))
            if (
                not value
                or span < 1
                or index + span > len(rows)
                or cell.get("colspan", "1") != "1"
            ):
                raise ValueError("BIT graduate table has an invalid cell or row span")
            columns[column] = value
            occupied_until[column] = index + span
        if cells:
            yield columns[0], columns[1], columns[2], columns[3]


def _programmes(offerings: list[_Offering], year: int) -> list[DiscoveredProgramme]:
    grouped: dict[tuple[str, str], list[_Offering]] = {}
    for row in offerings:
        grouped.setdefault((row.campus, row.name), []).append(row)
    programmes = []
    for (campus, name), entries in sorted(grouped.items()):
        languages = {entry.language for entry in entries}
        if len(languages) != 1:
            raise ValueError(
                f"BIT has conflicting teaching languages for {campus} {name}"
            )
        language = languages.pop()
        # Zhuhai now spells out both ampersands in this existing major.
        key = name.replace(
            "Aeronautics and Astronautics Science and Technology",
            "Aeronautics & Astronautics Science & Technology",
        )
        programmes.append(
            DiscoveredProgramme(
                id=f"bit-{slug(campus)}-{slug(key)}-master",
                name=f"{name} ({language})" if language else name,
                degree_type="Master",
                faculty=campus,
                department=" / ".join(sorted({entry.school for entry in entries})),
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    f"BIT's {year} international graduate guide lists this master's "
                    f"programme at the {campus}. Application periods are tracked "
                    "once at the international graduate admissions group level."
                ),
                parse_status="no-deadline",
                retrieval_method=BITAdapter.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
    if len({item.id for item in programmes}) != len(programmes):
        raise ValueError("BIT campus catalogue generated duplicate programme IDs")
    return programmes


def _period(match: re.Match[str]) -> tuple[date, date]:
    opens = datetime.strptime(f"{match[1]} {match[2]}", "%B %d %Y").date()
    closes = datetime.strptime(f"{match[3]} {match[4]}", "%B %d %Y").date()
    if opens > closes or opens.year < closes.year - 1:
        raise ValueError("BIT graduate application period has invalid dates")
    return opens, closes


def _application_windows(text: str) -> list[DiscoveredWindow]:
    general, _, scholarship_text = text.partition(
        "Chinese Government Scholarship (CSC)"
    )
    periods = {_period(match) for match in _APPLICATION.finditer(general)}
    if len(periods) != 1:
        raise ValueError("BIT guide did not expose one exact application period")
    opens, closes = periods.pop()
    rounds = [
        ("International graduate admissions", "international-students", opens, closes)
    ]
    _, _, type_b = scholarship_text.partition("University Program (Type B)")
    type_b = type_b.partition("Bilateral Program (Type A)")[0]
    previous_end = None
    for match in _SCHOLARSHIP.finditer(type_b):
        start, end = _period(match)
        if not opens <= start <= end <= closes or (
            previous_end and start <= previous_end
        ):
            raise ValueError(
                "BIT Type B rounds overlap or fall outside the admissions period"
            )
        previous_end = end
        rounds.append(
            (
                f"Chinese Government Scholarship (Type B) {match[5].lower()} round",
                "chinese-government-scholarship",
                start,
                end,
            )
        )
    return [
        DiscoveredWindow(
            round=label,
            applicant_categories=[category],
            opens_at=start.isoformat(),
            closes_at=end.isoformat(),
            intake=f"{closes.year} intake",
            source_url=GUIDE_URL,
            opens_at_basis="official",
        )
        for label, category, start, end in rounds
    ]
