from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)
from .official_catalog import normalise, slug
from .sjtu_catalogue import CatalogueRow, fetch_catalogue_rows, is_official_pdf

UNIVERSITY_ID = "shanghai-jiao-tong-university"
CATALOG_URL = "https://global.sjtu.edu.cn/en/study-sjtu/prospective/degree-programs/267"
APPLICATION_URL = "https://apply.sjtu.edu.cn/"
_ANTAI_MBA_URL = "https://mba.sjtu.edu.cn/recruit/apply.html"
_SAIF_MBA_URL = "https://mba.saif.sjtu.edu.cn/mba/international/"
_SAIF_EMBA_URL = "https://en.saif.sjtu.edu.cn/emba/admissions"
_SAIF_FINANCE_URL = "https://en.saif.sjtu.edu.cn/mf/admissions/application-process"
_COMPUTER_SCIENCE_ID = "sjtu-computer-science-technology-master"
_GUIDE_YEAR_RE = re.compile(
    r"\b(20\d{2}) SJTU International Graduate Admissions Guide\b"
)
_INTAKE_YEAR_RE = re.compile(r"Enrollment is scheduled for September (20\d{2})\b")
_CATALOGUE_LINK_RE = re.compile(
    r"(20\d{2}) Master's Programs in (Chinese|English)\.pdf"
)
_DATE_RE = r"([A-Z][a-z]+ \d{1,2}, 20\d{2})\s*:\s*"
_WINDOW_RULES = (
    (
        "Chinese Government Scholarship (Type B) first round",
        "chinese-government-scholarship",
        r"First-round application deadline for the Chinese Government Scholarship "
        r"through the University\.",
    ),
    (
        "Chinese Government Scholarship (Type B) final round",
        "chinese-government-scholarship",
        r"Final application deadline for the Chinese Government Scholarship "
        r"through the University\.",
    ),
    (
        "Shanghai Government/SJTU Scholarship",
        "international-students",
        r"Application deadline for the Shanghai Government Scholarship and SJTU "
        r"Scholarships\.",
    ),
    (
        "Self-funded",
        "international-students",
        r"Application deadline for self-funded applicants\.",
    ),
)


class SJTUAdapter(BaseProgrammeAdapter):
    """Discover international master's routes and the central admissions calendar."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL,)
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "sjtu-international-graduate-programmes"

    def __init__(
        self,
        minimum_expected_chinese_programmes: int = 55,
        minimum_expected_english_programmes: int = 57,
        target_intake_year: int = 2027,
        *,
        catalogue_loader: Callable[..., list[CatalogueRow]] = fetch_catalogue_rows,
    ) -> None:
        self.minimum_expected_programmes = {
            "chinese": minimum_expected_chinese_programmes,
            "english": minimum_expected_english_programmes,
        }
        self.target_intake_year = target_intake_year
        self.intake = f"Fall {target_intake_year}"
        self.catalogue_loader = catalogue_loader

    def parse_catalog_from_fetcher(
        self, fetcher: Callable[[str], str]
    ) -> DiscoveredCatalog:
        soup = BeautifulSoup(fetcher(CATALOG_URL), "html.parser")
        year, windows = _guide_windows(soup, earliest_year=self.target_intake_year)
        programmes = []
        for language, source_url in _catalogue_urls(soup, year).items():
            rows = self.catalogue_loader(
                source_url, expected_year=year, expected_language=language
            )
            minimum = self.minimum_expected_programmes[language]
            if len(rows) < minimum:
                raise ValueError(
                    f"SJTU official {language.title()}-taught catalogue only contained "
                    f"{len(rows)} master's programmes; expected at least {minimum}"
                )
            programmes.extend(_programmes(rows, language, source_url, year, windows))
        programmes.sort(key=lambda item: item.id)
        if len({programme.id for programme in programmes}) != len(programmes):
            raise ValueError("SJTU catalogue generated duplicate programme IDs")
        if windows and not any(
            programme.id == _COMPUTER_SCIENCE_ID for programme in programmes
        ):
            raise ValueError(
                "SJTU catalogue is missing the central application group's programme"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _catalogue_urls(soup: BeautifulSoup, expected_year: int) -> dict[str, str]:
    urls: dict[str, set[str]] = {"chinese": set(), "english": set()}
    for link in soup.select("a[href]"):
        title = normalise(link.get_text(" ", strip=True)).replace("’", "'")
        match = _CATALOGUE_LINK_RE.fullmatch(title)
        if match is None or int(match[1]) != expected_year:
            continue
        source_url = urljoin(CATALOG_URL, str(link["href"]))
        if is_official_pdf(source_url):
            urls[match[2].lower()].add(source_url)
    if any(len(choices) != 1 for choices in urls.values()):
        raise ValueError(
            "SJTU guide did not link one current master's catalogue per language"
        )
    return {language: choices.pop() for language, choices in urls.items()}


def _guide_windows(
    soup: BeautifulSoup, *, earliest_year: int
) -> tuple[int, list[DiscoveredWindow]]:
    text = normalise(soup.get_text(" ", strip=True))
    guide_years = set(_GUIDE_YEAR_RE.findall(text))
    intake_years = set(_INTAKE_YEAR_RE.findall(text))
    if len(guide_years) != 1 or guide_years != intake_years:
        raise ValueError("SJTU guide and stated September intake years do not match")
    year = int(guide_years.pop())
    if year < earliest_year:
        return year, []

    opening = _schedule_date(text, r"Applications open\.")
    windows = []
    for round_name, category, label in _WINDOW_RULES:
        closing = _schedule_date(text, label)
        if not date(year - 1, 1, 1) <= opening <= closing < date(year, 9, 1):
            raise ValueError(f"SJTU {round_name} dates do not match the stated intake")
        windows.append(
            DiscoveredWindow(
                round=round_name,
                applicant_categories=[category],
                opens_at=opening.isoformat(),
                closes_at=closing.isoformat(),
                intake=f"Fall {year}",
                source_url=CATALOG_URL,
                opens_at_basis="official",
            )
        )
    if windows[0].closes_at >= windows[1].closes_at:
        raise ValueError("SJTU Type B first round does not precede the final round")
    return year, windows


def _schedule_date(text: str, label: str) -> date:
    matches = set(re.findall(_DATE_RE + label, text))
    if len(matches) != 1:
        raise ValueError(f"SJTU guide did not identify one exact date for {label}")
    return datetime.strptime(matches.pop(), "%B %d, %Y").date()


def _programmes(
    rows: list[CatalogueRow],
    language: str,
    source_url: str,
    year: int,
    windows: list[DiscoveredWindow],
) -> list[DiscoveredProgramme]:
    programmes = []
    for row in rows:
        existing_cs = (language, row.school_code, row.major_code) == (
            "english",
            "033",
            "081200",
        )
        if existing_cs:
            programme_id = _COMPUTER_SCIENCE_ID
            programme_name = "Master in Computer Science and Technology"
        else:
            suffix = f"-{slug(row.variant)}" if row.variant else ""
            programme_id = (
                f"sjtu-{slug(row.name)}-{row.school_code}-"
                f"{row.major_code.lower()}-{language}{suffix}-master"
            )
            label = (
                "French-taught"
                if "Programs in French" in row.faculty
                else f"{language.title()}-taught"
            )
            if row.variant == "CLGO Full-time":
                label = "Chinese and English"
            if row.variant:
                label = f"{label}, {row.variant}"
            base_name = (
                row.name
                if row.name.lower().startswith("master ")
                else f"Master in {row.name}"
            )
            programme_name = f"{base_name} ({label})"

        # The existing CS record belongs to the central programme group. Use it
        # to record the group calendar once, without assigning deadlines to each PDF row.
        group_windows = windows if existing_cs else []
        if group_windows:
            deadline_text = (
                f"The official Fall {year} guide gives these exact dates for SJTU's "
                "central international graduate admissions group. Both Chinese "
                "Government Scholarship rounds apply to Type B through SJTU. "
                "Applicants should check separate requirements for their programme."
            )
        else:
            deadline_text = (
                f"Listed in the official Fall {year} international master's catalogue. "
                "Check the central guide and the school's programme-specific schedule."
            )
        programmes.append(
            DiscoveredProgramme(
                id=programme_id,
                name=programme_name,
                degree_type="Master",
                faculty=row.faculty,
                department=row.name,
                source_url=source_url,
                application_url=_application_url(row),
                windows=group_windows,
                deadline_text=deadline_text,
                parse_status="parsed" if group_windows else "no-deadline",
                retrieval_method="official-international-master-pdf-and-admissions-guide",
                evidence_quality="official-full-text",
            )
        )
    return programmes


def _application_url(row: CatalogueRow) -> str:
    match (row.school_code, row.major_code):
        case ("120", "125100"):
            return _ANTAI_MBA_URL
        case ("380", "125100"):
            return _SAIF_EMBA_URL if "EMBA" in row.name else _SAIF_MBA_URL
        case ("380", "025100"):
            return _SAIF_FINANCE_URL
        case _:
            return APPLICATION_URL
