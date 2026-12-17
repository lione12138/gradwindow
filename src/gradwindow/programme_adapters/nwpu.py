from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

GUIDE_URL = "https://studyat.nwpu.edu.cn/info/1303/8791.htm"
APPLICATION_URL = "http://admission.nwpu.edu.cn/"

_GUIDE_RE = re.compile(
    r"(20\d{2}) NPU Master Program Application Guide for International Students"
)
_CATALOGUE_RE = re.compile(r"Master Majors for (20\d{2}) Intake")
_CATALOGUE_URL = re.compile(r"https://studyat\.nwpu\.edu\.cn/info/1203/\d+\.htm")
_MEDIA_2027 = {"English": 32, "Chinese": 4, "English/Chinese": 6}
_BATCHES = ("First batch", "Second batch", "Third batch", "Fourth batch")
_DATE = r"[A-Z][a-z]+ \d{1,2}\s*,\s*20\s*\d{2}"
_WINDOW_RE = re.compile(
    r"The\s+(?P<round>first|second|third|fourth)\s+batch\s*:\s*"
    rf"(?P<opens>{_DATE})\s*[-–—]\s*(?P<closes>{_DATE})\b",
    re.IGNORECASE,
)


class NPUAdapter:
    university_id = "northwestern-polytechnical-university"
    catalog_url = GUIDE_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_URL,)
    retrieval_method = "official-international-master-catalogue-html"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "nwpu-international-master-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int | None = None,
        maximum_expected_programmes: int = 55,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        guide = BeautifulSoup(fetcher(GUIDE_URL), "html.parser")
        text = normalise(guide.get_text(" ", strip=True))
        years = set(_GUIDE_RE.findall(text))
        if len(years) != 1 or "Fall Semester Intake Only" not in text:
            raise ValueError("NPU guide does not identify one autumn master's intake")
        year = int(years.pop())
        windows = _application_windows(text, year)
        source_url = _catalogue_url(guide, year)
        programmes, media = _programmes(fetcher(source_url), source_url, year)
        minimum = self.minimum_expected_programmes
        if minimum is None:
            # The 2027 list shrank below the old floor. Require its full school,
            # major and teaching-medium counts before replacing pending data.
            if year == 2027:
                schools = {p.faculty for p in programmes}
                if len(schools) != 21 or media != _MEDIA_2027:
                    raise ValueError(
                        f"NPU 2027 catalogue has {len(schools)} schools and "
                        f"{len(programmes)} majors with teaching media {dict(media)}. "
                        f"Expected 21 schools and {_MEDIA_2027}."
                    )
                minimum = sum(_MEDIA_2027.values())
            else:
                minimum = 45
        if not minimum <= len(programmes) <= self.maximum_expected_programmes:
            raise ValueError(
                f"NPU catalogue contained {len(programmes)} master's programmes; "
                f"expected {minimum}-{self.maximum_expected_programmes}"
            )
        self.catalog_url = source_url
        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International master's admissions",
                degree_type="Master",
                faculty="International College",
                department="International College",
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=(
                    "NPU's master's guide lists four application batches for "
                    f"Autumn {year}. Check the submission times and separate "
                    "scholarship requirements in the guide."
                ),
                parse_status="parsed",
                retrieval_method="official-international-master-guide-html",
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=windows[0].opens_at,
            programmes=programmes,
        )


def _catalogue_url(guide: BeautifulSoup, year: int) -> str:
    links = {
        urljoin(GUIDE_URL, str(link["href"]))
        for paragraph in guide.select("p")
        if f"{year} Master Major list" in normalise(paragraph.get_text(" ", strip=True))
        for link in paragraph.select("a[href]")
    }
    if len(links) != 1 or not _CATALOGUE_URL.fullmatch(url := links.pop()):
        raise ValueError(
            f"NPU guide has no unique official {year} master's catalogue link"
        )
    return url


def _programmes(
    html: str, source_url: str, year: int
) -> tuple[list[DiscoveredProgramme], Counter[str]]:
    soup = BeautifulSoup(html, "html.parser")
    tables = [
        table
        for table in soup.select("table")
        if set(_CATALOGUE_RE.findall(normalise(table.get_text(" ", strip=True))))
        == {str(year)}
    ]
    if len(tables) != 1:
        raise ValueError(f"NPU catalogue does not identify one {year} master's table")
    programmes: dict[str, DiscoveredProgramme] = {}
    media: Counter[str] = Counter()
    faculty = ""
    remaining = 0
    header_seen = False
    for row in tables[0].select("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        values = [_english_name(cell.get_text(" ", strip=True)) for cell in cells]
        if not header_seen:
            header_seen = values[:3] == ["School", "Major", "Medium"]
            continue
        if not remaining and len(cells) == 4:
            faculty, name, medium, _ = values
            remaining = int(str(cells[0].get("rowspan", 1)))
        elif remaining and len(cells) == 2:
            name, medium = values
        else:
            raise ValueError("NPU catalogue has an incomplete school or major row")
        remaining -= 1
        medium = medium.replace(" ", "")
        if (
            not name
            or not faculty.startswith("School of ")
            or medium not in _MEDIA_2027
        ):
            raise ValueError(
                "NPU catalogue has an invalid school, major or teaching medium"
            )
        media[medium] += 1
        programme_id = f"nwpu-{slug(faculty)}-{slug(name)}-master"
        if programme_id in programmes:
            raise ValueError(f"NPU catalogue repeats {programme_id}")
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type="Master",
            faculty=faculty,
            department=faculty,
            source_url=source_url,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                f"Programme is listed in NPU's official {year} international "
                f"master's catalogue with {medium} teaching "
                "medium. Shared application batches are represented once at "
                "programme-group scope."
            ),
            parse_status="no-deadline",
            retrieval_method=NPUAdapter.retrieval_method,
            evidence_quality="official-full-text",
        )
    if remaining or not header_seen:
        raise ValueError("NPU master's catalogue table is incomplete")
    return sorted(
        programmes.values(),
        key=lambda item: (item.faculty.casefold(), item.name.casefold()),
    ), media


def _english_name(value: str) -> str:
    value = normalise(value).replace("✭", " ").replace('"', "'")
    match = re.search(r"[A-Za-z]", value)
    return normalise(value[match.start() :]) if match else ""


def _application_windows(text: str, year: int) -> list[DiscoveredWindow]:
    period = text.partition("Application Period:")[2].partition(
        "Admission Requirements:"
    )[0]
    windows = []
    previous_close = ""
    for match in _WINDOW_RE.finditer(period):
        opens = _date(match.group("opens"))
        closes = _date(match.group("closes"))
        if (
            not (f"{year - 1}-01-01" <= opens <= closes <= f"{year}-12-31")
            or opens <= previous_close
        ):
            raise ValueError("NPU batches overlap or fall outside the intake cycle")
        previous_close = closes
        windows.append(
            DiscoveredWindow(
                round=f"{match.group('round').title()} batch",
                applicant_categories=["international-students"],
                opens_at=opens,
                closes_at=closes,
                intake=f"Autumn {year}",
                source_url=GUIDE_URL,
                opens_at_basis="official",
            )
        )
    if tuple(w.round for w in windows) != _BATCHES or not previous_close.startswith(
        str(year)
    ):
        raise ValueError(
            f"NPU guide must list four exact, ordered batches ending in {year}"
        )
    return windows


def _date(value: str) -> str:
    compact = re.sub(r"(?<=\d)\s+(?=\d)", "", normalise(value))
    compact = re.sub(r"\s*,\s*", ", ", compact)
    return datetime.strptime(compact, "%B %d, %Y").date().isoformat()
