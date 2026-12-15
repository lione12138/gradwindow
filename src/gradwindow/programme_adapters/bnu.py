from __future__ import annotations

import json
import re
from datetime import date, datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = (
    "https://admission-is.bnu.edu.cn/english/admissionprogram/"
    "postgraduateprogram/masterdegree/majorcatalog2/index.html"
)
GUIDE_URL = (
    "https://admission-is.bnu.edu.cn/english/admissionprogram/"
    "postgraduateprogram/masterdegree/admissionbrochure2/index.html"
)
APPLICATION_URL = "https://international.bnu.edu.cn/"

_SCHOOL_RE = re.compile(r"^\d{3}\s+(?P<name>\D.+)$")
_MAJOR_RE = re.compile(r"^\d{4}[A-Z0-9]\d\s+(?P<name>\D.+)$")
_CATALOGUE_RE = re.compile(
    r"(20\d{2}) Majors Catalog of Master's Program for International Students"
)
_GUIDE_RE = re.compile(r"(20\d{2}) BNU Master/Ph\.D\. Admission Brochure")
_SCHOLARSHIP_RE = re.compile(
    r"Applicants for Chinese Government Scholarships are required to submit "
    r"the online application by ([A-Z][a-z]+ \d{1,2}, 20\d{2})\b",
    re.IGNORECASE,
)
_WINDOW_RE = re.compile(
    r"Online Application Period\s*:?\s*From ([A-Z][a-z]+ \d{1,2}, 20\d{2}) "
    r"to ([A-Z][a-z]+ \d{1,2}, 20\d{2})\b",
    re.IGNORECASE,
)


class BNUAdapter:
    university_id = "beijing-normal-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, GUIDE_URL)
    retrieval_method = "official-international-master-catalogue-xlsx"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "bnu-international-master-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 70,
        maximum_expected_programmes: int = 90,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        landing = fetcher(CATALOG_URL)
        # Older discovery snapshots may contain the workbook itself.
        direct_workbook = landing.lstrip().startswith("{")
        year, windows = _application_windows(
            fetcher(GUIDE_URL), require_title=not direct_workbook
        )
        source_url = CATALOG_URL if direct_workbook else _workbook_url(landing, year)
        programmes = _programmes(
            landing if direct_workbook else fetcher(source_url),
            source_url=source_url,
            year=year,
        )
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"BNU catalogue contained {len(programmes)} master's programmes; "
                f"expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        programmes.append(
            DiscoveredProgramme(
                id="bnu-international-master-admissions",
                name="International master's admissions",
                degree_type="Master",
                faculty="Admission Office",
                department="Admission Office",
                source_url=GUIDE_URL,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=(
                    f"BNU's {year} master's brochure gives these dates for its own "
                    "online application system. Check separate scholarship and "
                    "paper-document submission requirements."
                ),
                parse_status="parsed",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(
            application_opens_at=windows[0].opens_at, programmes=programmes
        )


def _workbook_url(html: str, year: int) -> str:
    links = set()
    for link in BeautifulSoup(html, "html.parser").select("a[href]"):
        label = normalise(link.get_text(" ", strip=True)).replace("’", "'")
        match = _CATALOGUE_RE.fullmatch(label)
        if not match or int(match[1]) != year:
            continue
        url = urljoin(CATALOG_URL, str(link["href"]))
        parsed = urlparse(url)
        if (
            parsed.scheme == "https"
            and parsed.hostname == "admission-is.bnu.edu.cn"
            and parsed.path.lower().endswith(".xlsx")
        ):
            links.add(url)
    if len(links) != 1:
        raise ValueError(
            f"BNU did not expose one official {year} master's catalogue link"
        )
    return links.pop()


def _programmes(
    payload: str, *, source_url: str, year: int
) -> list[DiscoveredProgramme]:
    try:
        workbook = json.loads(payload)
        rows = workbook["worksheets"][0]["rows"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("BNU catalogue did not return a readable workbook") from exc

    if source_url != CATALOG_URL:
        title = (
            normalise(rows[0][0] or "").replace("’", "'") if rows and rows[0] else ""
        )
        match = _CATALOGUE_RE.search(title)
        if not match or int(match[1]) != year:
            raise ValueError("BNU workbook title does not match the master's intake")

    faculty = ""
    programme_id = ""
    majors: dict[str, tuple[str, str]] = {}
    languages: dict[str, set[str]] = {}
    zhuhai: set[str] = set()
    for row in rows:
        if not isinstance(row, list) or len(row) < 2:
            continue
        english = normalise(row[1] or "")
        school_match = _SCHOOL_RE.match(english)
        if school_match:
            faculty = normalise(school_match.group("name"))
            programme_id = ""
            continue
        major_match = _MAJOR_RE.match(english)
        if major_match:
            if not faculty:
                raise ValueError("BNU master's catalogue has a major without a school")
            name = normalise(major_match.group("name"))
            # Preserve identifiers when an official faculty name uses "&" for "and".
            faculty_id = slug(faculty.replace(" & ", " and "))
            programme_id = f"bnu-{faculty_id}-{slug(name)}-master"
            majors[programme_id] = (faculty, name)
        elif not re.match(r"^\d{2}\s", english):
            continue

        # Language and campus may be on the major itself or on a direction below it.
        if programme_id and len(row) >= 3:
            language = {"中文": "Chinese", "英文": "English"}.get(row[2])
            if language:
                languages.setdefault(programme_id, set()).add(language)
            notice = str(row[6] or "") if len(row) >= 7 else ""
            if "珠海校区" in notice or "Zhuhai Campus" in notice:
                zhuhai.add(programme_id)

    programmes = []
    for programme_id, (faculty, name) in majors.items():
        evidence = (
            f"Programme is listed in BNU's official {year} international "
            "master's catalogue. Its shared exact application period is "
            "represented once at programme-group scope."
        )
        if programme_id in languages:
            taught_in = " and ".join(sorted(languages[programme_id]))
            evidence += f" Listed teaching languages include {taught_in}."
        if programme_id in zhuhai:
            evidence += " The catalogue lists study at the Zhuhai campus."
        programmes.append(
            DiscoveredProgramme(
                id=programme_id,
                name=name,
                degree_type="Master",
                faculty=faculty,
                department=faculty,
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=evidence,
                parse_status="no-deadline",
                retrieval_method=BNUAdapter.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
    return sorted(
        programmes,
        key=lambda item: (item.faculty.casefold(), item.name.casefold()),
    )


def _application_windows(
    html: str, *, require_title: bool
) -> tuple[int, list[DiscoveredWindow]]:
    text = normalise(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    text = re.sub(r"(?<=\d)\s+(?=\d)", "", text)
    periods = set(_WINDOW_RE.findall(text))
    if len(periods) != 1:
        raise ValueError("BNU brochure did not expose its exact application period")
    opens, closes = (datetime.strptime(d, "%B %d, %Y").date() for d in periods.pop())
    year = closes.year
    titles = set(_GUIDE_RE.findall(text))
    if (require_title or titles) and titles != {str(year)}:
        raise ValueError("BNU guide title does not match the application intake")
    if not date(year - 1, 1, 1) <= opens <= closes:
        raise ValueError("BNU application period falls outside the intake")
    deadlines = [
        ("International master's admissions", "international-students", closes)
    ]
    section = _WINDOW_RE.split(text, maxsplit=1)[-1].split("IV. Application Fee")[0]
    scholarship_dates = set(_SCHOLARSHIP_RE.findall(section))
    if "Chinese Government Scholarship" in section:
        if len(scholarship_dates) != 1:
            raise ValueError(
                "BNU scholarship period has no unambiguous submission date"
            )
        deadline = datetime.strptime(scholarship_dates.pop(), "%B %d, %Y").date()
        if not opens <= deadline <= closes:
            raise ValueError("BNU scholarship deadline falls outside the online period")
        deadlines.append(
            (
                "BNU online application for Chinese Government Scholarship applicants",
                "chinese-government-scholarship",
                deadline,
            )
        )
    return year, [
        DiscoveredWindow(
            round=label,
            applicant_categories=[category],
            opens_at=opens.isoformat(),
            closes_at=deadline.isoformat(),
            intake=f"{year} intake",
            source_url=GUIDE_URL,
            opens_at_basis="official",
        )
        for label, category, deadline in deadlines
    ]
