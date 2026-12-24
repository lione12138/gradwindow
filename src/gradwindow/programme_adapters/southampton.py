from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .applicant_deadlines import DeadlineRule, applicant_deadlines
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
)

UNIVERSITY_ID = "university-of-southampton"
CATALOG_URL = "https://www.southampton.ac.uk/courses/postgraduate-taught"
APPLICATION_URL = "https://www.southampton.ac.uk/study/postgraduate-taught/apply"

MASTER_DEGREES = {"MA", "MBA", "LLM", "MMus", "MPA", "MPH", "MRes", "MSc"}
DATE_TEXT = (
    r"\d{1,2}(?:st|nd|rd|th)?\s+"
    r"(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+20\d{2}"
)
APPLICANT_DEADLINES = tuple(
    DeadlineRule(
        re.compile(
            rf"\b{label} (?:students|applicants)\b.{{0,260}}?(?P<date>{DATE_TEXT})",
            re.I,
        ),
        f"{label} students",
        category,
    )
    for label, category in (
        ("UK", "domestic-students"),
        ("International", "international-students"),
    )
)
MAIN_DEADLINE = DeadlineRule(
    re.compile(
        rf"(?:deadline to apply|applications? (?:close|are expected to close|submitted by))"
        rf".{{0,180}}?(?P<date>{DATE_TEXT})",
        re.I,
    ),
    "Main deadline",
)
UK_CLINICAL_DEADLINE = DeadlineRule(
    MAIN_DEADLINE.pattern,
    "UK clinical practitioners only",
    "domestic-students",
)
ATAS_DEADLINES = (
    DeadlineRule(
        re.compile(
            rf"International students The deadline for nationals (?:of countries )?requiring "
            rf"Academic Technology Approval Scheme \(ATAS\) to apply for this course is "
            rf"(?:\w+day )?(?P<date>{DATE_TEXT})",
            re.I,
        ),
        "ATAS required",
        "international-atas-required",
    ),
    DeadlineRule(
        re.compile(
            rf"Other nationalities need to apply by (?:\w+day )?(?P<date>{DATE_TEXT})",
            re.I,
        ),
        "ATAS exempt",
        "international-atas-exempt",
    ),
)
INTAKE_RE = re.compile(
    r"\bNext course starts\s+"
    r"(?P<intake>January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+(?P<year>20\d{2})\b",
    re.I,
)


class SouthamptonAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "missing"
    replace_pending_candidates = True

    def __init__(
        self,
        minimum_expected_programmes: int = 180,
        detail_workers: int = 10,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.detail_workers = detail_workers

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        programmes = _catalogue_programmes(fetcher(CATALOG_URL))
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "University of Southampton catalogue only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )

        def parse_one(programme: DiscoveredProgramme) -> DiscoveredProgramme:
            try:
                return _parse_detail(programme, fetcher(programme.source_url))
            except Exception as exc:
                return replace(
                    programme,
                    deadline_text=(
                        "Official course page could not be checked during "
                        f"discovery: {type(exc).__name__}: {str(exc)[:180]}"
                    ),
                )

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            detailed = list(executor.map(parse_one, programmes))
        return DiscoveredCatalog(application_opens_at=None, programmes=detailed)


def _catalogue_programmes(html: str) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    programmes: dict[str, DiscoveredProgramme] = {}
    for card in soup.select('li.course-list-item[data-study-level="pg_course"]'):
        link = card.find("a", href=True)
        heading = card.select_one("h3.card-title")
        if link is None or heading is None:
            continue
        degree_node = heading.find_previous("div")
        degree_type = _normalise(degree_node.get_text(" ", strip=True))
        if degree_type not in MASTER_DEGREES:
            continue
        title = _normalise(heading.get_text(" ", strip=True))
        if not title:
            continue
        name = f"{title} ({degree_type})"
        programme_id = f"southampton-{_slug(name)}"
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type=degree_type,
            faculty="",
            department="",
            source_url=urljoin(CATALOG_URL, link["href"]),
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                "Programme found in the official University of Southampton "
                "postgraduate taught catalogue; its course page did not publish "
                "an exact application deadline."
            ),
            parse_status="no-deadline",
            retrieval_method="official-page",
            evidence_quality="official-full-text",
        )
    return sorted(programmes.values(), key=lambda item: item.id)


def _parse_detail(
    programme: DiscoveredProgramme,
    html: str,
) -> DiscoveredProgramme:
    soup = BeautifulSoup(html, "html.parser")
    page_text = _normalise(soup.get_text(" ", strip=True))
    intake_match = INTAKE_RE.search(page_text)
    deadline_text = _deadline_section_text(soup)
    windows = []
    available_intakes = []
    if intake_match:
        intake = f"{intake_match.group('intake').title()} {intake_match.group('year')}"
        available_intakes = [intake]
        parsed_windows = _scoped_deadlines(
            deadline_text, intake, programme.source_url, page_text
        )
        intake_month = datetime.strptime(intake, "%B %Y").strftime("%Y-%m")
        explicit_deadline_intake = re.search(
            rf"\b(?:{intake}\s+(?:entry|intake)|(?:entry|intake)\s+in\s+{intake})\b",
            deadline_text,
            re.I,
        )
        # Some course pages update the next intake before the previous deadline copy.
        windows = [
            window
            for window in parsed_windows
            if window.closes_at[:7] <= intake_month
            and (window.closes_at[:4] == intake_month[:4] or explicit_deadline_intake)
        ]
        if len(windows) < len(parsed_windows):
            deadline_text = (
                f"Some dates could not be matched to the stated {intake} intake. "
                f"{deadline_text}"
            )
    elif deadline_text:
        deadline_text = (
            "The official course page did not identify a dated next intake for "
            f"these deadlines. {deadline_text}"
        )
    heading = soup.find("h1")
    title = _normalise(heading.get_text(" ", strip=True)) if heading else ""
    if not re.search(rf"\b{re.escape(programme.degree_type)}\b", title, re.I):
        title = programme.name
    programme_id = f"southampton-{_slug(title)}"
    # The MBA title lost its leading abbreviation while the URL stayed fixed.
    if (
        programme_id == "southampton-master-of-business-administration-mba"
        and programme.source_url
        == "https://www.southampton.ac.uk/courses/master-of-business-administration-masters-mba"
    ):
        programme_id = "southampton-mba-master-of-business-administration-mba"
    return replace(
        programme,
        id=programme_id,
        name=title,
        windows=windows,
        available_intakes=available_intakes,
        deadline_text=(
            deadline_text
            if deadline_text
            else (
                "The official course page did not publish an exact application "
                "closing date."
            )
        ),
        parse_status="incomplete" if windows else "no-deadline",
    )


def _requires_uk_clinical_role(page_text: str) -> bool:
    # Course availability is stated under fees. A UK fee alone says nothing
    # about eligibility, so require both the exclusion and clinical entry rules.
    text = page_text.casefold()
    return (
        "this course is not available to eu and international students" in text
        and (
            "current registration with a relevant uk professional body" in text
            or "current professional registration with the nursing & midwifery council"
            in text
        )
        and bool(
            re.search(
                r"\bcurrent job contract in an? (?:advanced (?:critical care|clinical practice)"
                r"|clinical or clinically related area)\b",
                text,
            )
        )
    )


def _scoped_deadlines(text: str, intake: str, source_url: str, page_text: str):
    if not re.search(r"\bATAS\b|Academic Technology Approval Scheme", text, re.I):
        fallback = (
            UK_CLINICAL_DEADLINE
            if _requires_uk_clinical_role(page_text)
            else MAIN_DEADLINE
        )
        return applicant_deadlines(
            text, intake, source_url, rules=APPLICANT_DEADLINES, fallback=fallback
        )

    # A partial split never establishes a deadline for all international students.
    uk = re.split(r"\bInternational (?:students|applicants)\b", text, flags=re.I)[0]
    windows = []
    if APPLICANT_DEADLINES[0].pattern.search(uk):
        windows = applicant_deadlines(
            uk,
            intake,
            source_url,
            rules=APPLICANT_DEADLINES[:1],
            fallback=MAIN_DEADLINE,
        )
    if all(
        len(rule.pattern.findall(text)) == 1 for rule in ATAS_DEADLINES
    ) and not re.search(r"\bpart.time\b", text, re.I):
        windows.extend(
            applicant_deadlines(
                text, intake, source_url, rules=ATAS_DEADLINES, fallback=MAIN_DEADLINE
            )
        )
    return windows


def _deadline_section_text(soup: BeautifulSoup) -> str:
    for heading in soup.find_all(["h2", "h3", "h4"]):
        if _normalise(heading.get_text(" ", strip=True)).lower() != (
            "application deadlines"
        ):
            continue
        parent = heading.parent
        return _normalise(parent.get_text(" ", strip=True))
    return ""


def _slug(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore")
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.decode().lower()).strip("-")


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
