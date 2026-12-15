from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from unicodedata import normalize
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = "https://global.scu.edu.cn/oso/article/index/1073"
NOTICES_URL = "https://global.scu.edu.cn/oso/article/index/28"
GUIDE_URL = (
    "https://global.scu.edu.cn/oso/article/details/"
    "26d7342c-12a9-4441-8748-2b549c0be104?lang=en"
)
APPLICATION_URL = "https://scu.17gz.org/member/login.do"
_GUIDE_TITLE = re.compile(r"\b(20\d{2}) SCU Admission Guide\b", re.I)
_DATE = r"([A-Z][a-z]+ \d{1,2}, 20\d{2})"
_BATCH = re.compile(rf"Batch (\d+):\s*{_DATE} to {_DATE}", re.I)
_LEGACY_PERIOD = re.compile(rf"Application Period:\s*{_DATE}\s*[-–—]+\s*{_DATE}", re.I)
_LANGUAGE = {"汉语 Chinese": "Chinese", "英语 English": "English"}


@dataclass(frozen=True, slots=True)
class _Route:
    faculty: str
    name: str
    native_name: str = ""
    language: str = ""
    qualification: str = ""

    @property
    def identity(self) -> str:
        # The current translation uses School for the same chemical engineering faculty.
        faculty = (
            "College of Chemical Engineering"
            if self.faculty == "School of Chemical Engineering"
            else self.faculty
        )
        return f"sichuan-{slug(faculty)}-{slug(self.name)}"


class SichuanAdapter:
    university_id = "sichuan-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Autumn intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, NOTICES_URL)
    retrieval_method = "official-international-programme-catalogue"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "sichuan-international-graduate-admissions"

    def __init__(self, minimum_expected_programmes: int = 240) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        soup = BeautifulSoup(fetcher(CATALOG_URL), "html.parser")
        warnings = []
        if "Medium of Instruction" in normalise(soup.get_text(" ", strip=True)):
            routes = _numbered_routes(soup, warnings)
            year, guide_url = _latest_guide(fetcher(NOTICES_URL))
            windows = _batches(fetcher(guide_url), year, guide_url)
        else:
            routes = _legacy_routes(soup)
            guide_url = GUIDE_URL
            windows = [_legacy_window(fetcher(guide_url))]
        programmes = _programmes(routes)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                f"Sichuan catalogue contained {len(programmes)} master's programmes; "
                f"expected at least {self.minimum_expected_programmes}"
            )
        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International graduate admissions",
                degree_type="Master/Doctoral",
                faculty="Overseas Students Office",
                department="Overseas Students Office",
                source_url=guide_url,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=(
                    f"Sichuan University's official {windows[0].intake} guide gives "
                    "these general graduate admission dates. Scholarships have "
                    "separate deadlines and eligibility requirements."
                ),
                parse_status="parsed",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=windows[0].opens_at,
            programmes=programmes,
            warnings=warnings,
        )


def _numbered_routes(
    soup: BeautifulSoup, warnings: list[dict[str, object]]
) -> list[_Route]:
    routes = []
    for table in soup.select("table"):
        if "Medium of Instruction" not in normalise(table.get_text(" ", strip=True)):
            continue
        for row in table.select("tr"):
            cells = [
                normalise(normalize("NFKC", cell.get_text(" ", strip=True)))
                for cell in row.select("th,td")
            ]
            if not cells or cells[0] in {"序号", "Serial Number"}:
                continue
            # An optional first column numbers the college and spans several majors.
            if len(cells) not in {5, 6}:
                raise ValueError("Sichuan catalogue has an unexpected column count")
            faculty, serial, major, medium, duration = cells[-5:]
            if serial != str(len(routes) + 1):
                raise ValueError(
                    f"Sichuan catalogue has a missing or duplicate serial near {serial}"
                )
            language = _LANGUAGE.get(medium)
            if not language:
                raise ValueError(
                    f"Sichuan major {serial} has an unknown teaching language"
                )
            name = _english(major)
            native_name = re.split(r"[A-Za-z]", major, maxsplit=1)[0].strip()
            if "专硕" in native_name and "academic master" in name.casefold():
                warnings.append(
                    {
                        "reason": "conflicting-degree-labels",
                        "sourceUrl": CATALOG_URL,
                        "serial": serial,
                        "title": major,
                    }
                )
                name = name.split("(", 1)[0].strip()
            qualifications = [
                label
                for marker, label in (
                    ("专业学位", "Professional"),
                    ("学术学位", "Academic"),
                )
                if marker in duration
            ]
            routes.append(
                _Route(
                    _english(faculty),
                    name,
                    native_name,
                    language,
                    " / ".join(qualifications),
                )
            )
    return routes


def _english(text: str) -> str:
    match = re.search(r"[A-Za-z][^\u3400-\u9fff]*", text)
    if not match:
        raise ValueError("Sichuan catalogue has an incomplete English label")
    value = re.sub(r"\(\s+", "(", match[0].strip())
    value = re.sub(r"\s+([,)])", r"\1", value)
    return value.replace(")(", ") (")


def _legacy_routes(soup: BeautifulSoup) -> list[_Route]:
    faculty = "Sichuan University"
    routes = {}
    for row in soup.select("tr"):
        cells = [normalise(c.get_text(" ", strip=True)) for c in row.select("th,td")]
        if len(cells) >= 6 and cells[0].casefold() != "master's degree":
            if re.search(r"[A-Za-z]", cells[2]):
                faculty = _english(cells[2])
        elif len(cells) >= 2 and cells[0].casefold() == "master's degree" and cells[1]:
            route = _Route(faculty, cells[1])
            routes[route.identity] = route
    return list(routes.values())


def _programmes(routes: list[_Route]) -> list[DiscoveredProgramme]:
    programmes = {}
    major_counts = Counter((route.identity, route.language) for route in routes)
    counts = Counter(
        (route.identity, route.language, route.qualification) for route in routes
    )
    for route in routes:
        identity = route.identity
        if route.language == "English":
            identity += "-english"
        if route.qualification and major_counts[route.identity, route.language] > 1:
            identity += "-" + slug(route.qualification)
        name = route.name
        if counts[route.identity, route.language, route.qualification] > 1:
            # 城乡规划 and 城乡规划学 share one English title and teaching language.
            # Keep their identities independent of the display order in each catalogue.
            if not route.native_name:
                raise ValueError("Sichuan catalogue has indistinguishable majors")
            identity += "-" + sha256(route.native_name.encode()).hexdigest()[:10]
            name += f" ({route.native_name})"
        if route.language:
            label = f"{route.language}-taught"
            if route.qualification:
                label += f", {route.qualification}"
            name += f" ({label})"
        programme_id = f"{identity}-master"
        if programme_id in programmes:
            raise ValueError(f"Sichuan catalogue has duplicate route {programme_id}")
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type="Master",
            faculty=route.faculty,
            department=route.faculty,
            source_url=CATALOG_URL,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                "Listed in Sichuan University's international master's catalogue. "
                "The graduate group's general application dates are tracked separately."
            ),
            parse_status="no-deadline",
            retrieval_method=SichuanAdapter.retrieval_method,
            evidence_quality="official-full-text",
        )
    return sorted(
        programmes.values(), key=lambda p: (p.faculty.casefold(), p.name.casefold())
    )


def _latest_guide(html: str) -> tuple[int, str]:
    guides: dict[int, set[str]] = {}
    for link in BeautifulSoup(html, "html.parser").select("a[href]"):
        match = _GUIDE_TITLE.search(normalise(link.get_text(" ", strip=True)))
        if not match:
            continue
        url = urljoin(NOTICES_URL, str(link["href"]))
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "global.scu.edu.cn"
            or not parsed.path.startswith("/oso/article/details/")
        ):
            raise ValueError("Sichuan notice links an unexpected admissions guide")
        guides.setdefault(int(match[1]), set()).add(url)
    if not guides or len(guides[max(guides)]) != 1:
        raise ValueError("Sichuan notices did not identify one latest admissions guide")
    year = max(guides)
    return year, guides[year].pop()


def _batches(html: str, year: int, source_url: str) -> list[DiscoveredWindow]:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.select_one("h1")
    if not heading or _GUIDE_TITLE.findall(
        normalise(heading.get_text(" ", strip=True))
    ) != [str(year)]:
        raise ValueError("Sichuan admission guide does not match its notice year")
    lines = [
        normalise(p.get_text(" ", strip=True)).replace("’", "'")
        for p in soup.select("p")
    ]
    try:
        start = lines.index("1. When to Apply") + 1
        end = lines.index("2. How to Apply", start)
    except ValueError as exc:
        raise ValueError("Sichuan guide has no graduate application section") from exc
    section = [line for line in lines[start:end] if line]
    if not section or "Master's Degree Program" not in section[0]:
        raise ValueError("Sichuan application dates do not cover master's degrees")
    windows = []
    for index, line in enumerate(section[1:], start=1):
        match = _BATCH.fullmatch(line)
        if not match or int(match[1]) != index:
            raise ValueError("Sichuan has a missing or malformed application batch")
        opening, closing = _dates(match[2], match[3])
        if not date(year - 1, 1, 1) <= opening <= closing < date(year, 9, 1) or (
            windows and opening.isoformat() <= windows[-1].closes_at
        ):
            raise ValueError("Sichuan batch dates overlap or do not match the intake")
        windows.append(_window(opening, closing, year, source_url, f" batch {index}"))
    if len(windows) != 4:
        raise ValueError(
            "Sichuan guide did not expose all four general application batches"
        )
    return windows


def _legacy_window(html: str) -> DiscoveredWindow:
    text = normalise(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    match = _LEGACY_PERIOD.search(text)
    if not match:
        raise ValueError("Sichuan guide did not expose its exact application period")
    opening, closing = _dates(match[1], match[2])
    if opening > closing:
        raise ValueError("Sichuan application dates are reversed")
    return _window(opening, closing, closing.year, GUIDE_URL, "")


def _dates(start: str, end: str) -> tuple[date, date]:
    return datetime.strptime(start, "%B %d, %Y").date(), datetime.strptime(
        end, "%B %d, %Y"
    ).date()


def _window(
    opening: date, closing: date, year: int, source_url: str, suffix: str
) -> DiscoveredWindow:
    return DiscoveredWindow(
        round=f"International graduate admissions{suffix}",
        applicant_categories=["international-students"],
        opens_at=opening.isoformat(),
        closes_at=closing.isoformat(),
        intake=f"Autumn {year}",
        source_url=source_url,
        opens_at_basis="official",
    )
