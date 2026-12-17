from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = "https://sie.tju.edu.cn/en/xwxm/MASTERPROGRAMS/"
APPLICATION_URL = "https://tju.at0086.cn/StuApplication/NewIndex.aspx"
_GUIDE = re.compile(r"Admission to Master Programs of Tianjin University (20\d{2})")
_WORKBOOK = re.compile(
    r"Please click here for catalog of Master programs (20\d{2})\s*\.?"
)

_WINDOW_RE = re.compile(
    r"Application\s+Schedule\s*:\s*"
    r"(?P<opens>[A-Z][a-z]+\s+\d{1,2}(?:st|nd|rd|th)?\s*,?\s*"
    r"2\s*0\s*\d\s*\d)"
    r"\s*[-–—]\s*"
    r"(?P<closes>[A-Z][a-z]+\s+\d{1,2}(?:st|nd|rd|th)?\s*,?\s*"
    r"2\s*0\s*\d\s*\d)",
    re.IGNORECASE,
)


class TianjinAdapter:
    university_id = "tianjin-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL,)
    retrieval_method = "official-international-master-catalogue-xlsx"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "tianjin-international-master-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int | None = None,
        maximum_expected_programmes: int | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        year, guide_url = _latest_guide(fetcher(CATALOG_URL))
        page = BeautifulSoup(fetcher(guide_url), "html.parser")
        text = normalise(page.get_text(" ", strip=True))
        counts = re.search(
            r"currently offers (\d+) master's programs.*?while (\d+) programs are available in English",
            text,
        )
        if (
            not counts
            or "Applicants must be non-Chinese citizens" not in text
            or "registration is held in late August or early September" not in text
            or not page.find("a", href=APPLICATION_URL)
        ):
            raise ValueError(
                "Tianjin guide has an unverified audience, catalogue size or intake"
            )
        total, english = map(int, counts.groups())
        opens_at, closes_at = _application_window(text, year)
        source = _workbook_url(page, guide_url, year)
        programmes = _programmes(fetcher(source), source, year, english)
        # The 2027 guide and workbook agree on 118 routes. Check both
        # language and school coverage before replacing the previous list.
        minimum = self.minimum_expected_programmes
        if minimum is None:
            minimum = 100
            if year == 2027:
                schools = {p.faculty for p in programmes}
                if (total, english, len(schools)) != (118, 39, 34):
                    raise ValueError("Tianjin 2027 catalogue coverage changed")
        maximum = self.maximum_expected_programmes
        if maximum is None:
            maximum = 118 if year == 2027 else 110
        if len(programmes) != total or not minimum <= total <= maximum:
            raise ValueError(
                f"Tianjin catalogue and guide counts need review: {len(programmes)} rows, "
                f"{total} advertised including {english} English-taught."
            )
        programmes.append(
            DiscoveredProgramme(
                id=self.known_programme_window_scope_id,
                name="International master's admissions",
                degree_type="Master",
                faculty="International Education",
                department="",
                source_url=guide_url,
                application_url=APPLICATION_URL,
                windows=[
                    DiscoveredWindow(
                        round="International master's admissions",
                        applicant_categories=["international-students"],
                        opens_at=opens_at,
                        closes_at=closes_at,
                        intake=f"Autumn {year}",
                        source_url=guide_url,
                        opens_at_basis="official",
                    )
                ],
                deadline_text=(
                    f"Tianjin University's {year} guide lists the general international "
                    "master's application period. Scholarships have separate schedules "
                    "and programme eligibility rules."
                ),
                parse_status="parsed",
                retrieval_method="official-international-master-guide-html",
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=opens_at,
            programmes=programmes,
        )


def _latest_guide(html: str) -> tuple[int, str]:
    links: dict[int, set[str]] = {}
    for link in BeautifulSoup(html, "html.parser").select("a[href]"):
        match = _GUIDE.fullmatch(normalise(link.get_text(" ", strip=True)))
        if match:
            links.setdefault(int(match[1]), set()).add(
                urljoin(CATALOG_URL, str(link["href"]))
            )
    if not links:
        raise ValueError("Tianjin master's admissions listing is empty")
    year = max(links)
    if len(links[year]) != 1 or not re.fullmatch(
        re.escape(CATALOG_URL) + r"\d{6}/t\d{8}_\d+\.html", url := links[year].pop()
    ):
        raise ValueError("Tianjin listing lacks one current official master's guide")
    return year, url


def _workbook_url(page: BeautifulSoup, guide_url: str, year: int) -> str:
    urls = set()
    for link in page.select("a[href]"):
        label = re.sub(
            r"(?<=\d)\s+(?=\d)", "", normalise(link.get_text(" ", strip=True))
        )
        match = _WORKBOOK.fullmatch(label)
        if match and int(match[1]) == year:
            urls.add(urljoin(guide_url, str(link["href"])))
    if len(urls) != 1 or not re.fullmatch(
        re.escape(urljoin(guide_url, "./")) + r"W\d+\.xlsx", url := urls.pop()
    ):
        raise ValueError("Tianjin guide lacks a matching official master's workbook")
    return url


def _programmes(
    payload: str, source: str, year: int, english: int
) -> list[DiscoveredProgramme]:
    try:
        sheets = json.loads(payload)["worksheets"]
        if len(sheets) != 1 or sheets[0]["name"] != "Master":
            raise ValueError("Tianjin expected a single master's worksheet")
        rows = sheets[0]["rows"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise ValueError(
            "Tianjin catalogue did not return a readable workbook"
        ) from exc

    if (
        not rows
        or rows[0][2:5] != ["Majors", "所属学院", "School"]
        or rows[0][7:10] != ["Level", "授课语言中文", "Taught Language"]
    ):
        raise ValueError("Tianjin workbook headers changed")
    entries: list[tuple[str, str, str, str]] = []
    seen_rows: set[tuple[str, str, str, str]] = set()
    for index, row in enumerate(rows[1:], 1):
        if not isinstance(row, list) or len(row) < 10 or str(row[0]) != str(index):
            raise ValueError(
                f"Tianjin catalogue row {index} is incomplete or out of order"
            )
        chinese_name, name, faculty, degree_type, language, medium = (
            normalise(str(row[i] or "")) for i in (1, 2, 4, 7, 8, 9)
        )
        if (
            not all((name, faculty, chinese_name))
            or degree_type != "Master's Degree"
            or (language, medium) not in {("中文", "Chinese"), ("英文", "English")}
        ):
            raise ValueError(
                f"Tianjin catalogue row {index} has invalid programme details"
            )
        identity = (name, faculty, medium, chinese_name)
        if identity in seen_rows:
            raise ValueError("Tianjin catalogue contains a duplicate programme")
        seen_rows.add(identity)
        entries.append(identity)
    if sum(item[2] == "English" for item in entries) != english:
        raise ValueError("Tianjin English programme count disagrees with the guide")

    duplicate_keys: dict[tuple[str, str, str], set[str]] = {}
    for name, faculty, medium, chinese_name in entries:
        duplicate_keys.setdefault((name, faculty, medium), set()).add(chinese_name)

    programmes: dict[str, DiscoveredProgramme] = {}
    for name, faculty, medium, chinese_name in entries:
        variants = duplicate_keys[(name, faculty, medium)]
        suffix = ""
        display_detail = medium
        if len(variants) > 1:
            suffix = hashlib.sha256(chinese_name.encode("utf-8")).hexdigest()[:8]
            display_detail = f"{medium}, {chinese_name}"
        programme_id = f"tianjin-{slug(faculty)}-{slug(name)}-{slug(medium)}"
        if suffix:
            programme_id = f"{programme_id}-{suffix}"
        display_name = name if not display_detail else f"{name} ({display_detail})"
        if programme_id in programmes:
            raise ValueError("Tianjin catalogue has conflicting programme identifiers")
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=display_name,
            degree_type="Master",
            faculty=faculty,
            department="",
            source_url=source,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                f"Programme is listed in Tianjin University's official {year} "
                "international master's workbook. Its shared application "
                "schedule is represented once at programme-group scope."
            ),
            parse_status="no-deadline",
            retrieval_method="official-international-master-catalogue-xlsx",
            evidence_quality="official-full-text",
        )
    return sorted(
        programmes.values(),
        key=lambda item: (item.faculty.casefold(), item.name.casefold()),
    )


def _application_window(text: str, year: int) -> tuple[str, str]:
    schedule = text.partition("II. How to Apply")[2].partition(
        "Application Documents:"
    )[0]
    matches = list(_WINDOW_RE.finditer(schedule))
    if len(matches) != 1 or schedule.count("Application Schedule") != 1:
        raise ValueError("Tianjin guide did not expose one exact application schedule")
    opens, closes = (_date(matches[0].group(key)) for key in ("opens", "closes"))
    if opens > closes or int(opens[:4]) < year - 1 or int(closes[:4]) != year:
        raise ValueError("Tianjin schedule conflicts with the admission year")
    return opens, closes


def _date(value: str) -> str:
    compact = re.sub(r"(?<=\d)\s+(?=\d)", "", normalise(value))
    compact = re.sub(r"(\d{1,2})(?:st|nd|rd|th)", r"\1", compact, flags=re.I)
    compact = compact.replace(",", "")
    return datetime.strptime(compact, "%B %d %Y").date().isoformat()
