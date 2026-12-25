from __future__ import annotations

import concurrent.futures
import hashlib
import json
import math
import re
import unicodedata
from dataclasses import replace
from datetime import date
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from ..http_client import fetch_page
from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    ParserZeroResultError,
)

UNIVERSITY_ID = "the-university-of-queensland"
TARGET_INTAKE_YEAR = 2027
CATALOG_URL = (
    "https://study.uq.edu.au/study-options/programs?studentType=international&"
    "type=program&year=2027&level%5BPostgraduate%5D=Postgraduate"
)
APPLICATION_URL = "https://apply.uq.edu.au/"
BASE_URL = "https://study.uq.edu.au"
FINDER_PAGE_SIZE = 30
UQ_USER_AGENT = "GradWindow/1.0"

MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|"
    "November|December"
)
SEMESTER_DEADLINE = re.compile(
    r"To commence study in semester (?P<semester>[12]) - "
    rf"(?P<date>(?P<month>{MONTHS}) (?P<day>\d{{1,2}}) "
    r"of the (?P<year_ref>previous year|year of commencement))\.?",
    flags=re.IGNORECASE,
)


class UQAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "missing"
    intake = "Semester 1/2 2027"
    browser_fallback_limit = 10
    browser_wait_for_selectors = {
        CATALOG_URL: "a[href*='/study-options/programs/master-']"
    }

    def __init__(
        self,
        minimum_expected_programmes: int = 80,
        *,
        detail_workers: int = 2,
        target_intake_year: int = TARGET_INTAKE_YEAR,
        maximum_detail_failure_ratio: float = 0.2,
        detail_fetcher=None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.detail_workers = detail_workers
        self.target_intake_year = target_intake_year
        self.maximum_detail_failure_ratio = maximum_detail_failure_ratio
        self.detail_fetcher = detail_fetcher or _fetch_uq_html

    def parse_catalog_from_fetcher(self, fetcher) -> DiscoveredCatalog:
        first_page = fetcher(self.catalog_url)
        result_count = _finder_result_count(first_page)
        finder_pages = [first_page]
        for page in range(1, math.ceil(result_count / FINDER_PAGE_SIZE)):
            finder_pages.append(fetcher(f"{self.catalog_url}&page={page}"))

        programmes: dict[str, DiscoveredProgramme] = {}
        for finder_html in finder_pages:
            for clean_url in _finder_programme_urls(finder_html):
                slug = urlparse(clean_url).path.rstrip("/").split("/")[-1]
                programme_id = f"uq-{_slug(slug)}"
                source_url = f"{clean_url}?year={self.target_intake_year}"
                programmes[programme_id] = DiscoveredProgramme(
                    id=programme_id,
                    name=_title_from_slug(slug),
                    degree_type="Master",
                    faculty="",
                    department="",
                    source_url=source_url,
                    application_url=self.application_url,
                    windows=[],
                    deadline_text=(
                        "Programme found in UQ's official 2027 degree finder."
                    ),
                    parse_status="no-deadline",
                )
        values = sorted(programmes.values(), key=lambda item: item.id)
        if len(values) < self.minimum_expected_programmes:
            raise ValueError(
                f"UQ degree finder only contained {len(values)} master programmes; "
                f"expected at least {self.minimum_expected_programmes}"
            )

        def parse_one(
            programme: DiscoveredProgramme,
        ) -> tuple[DiscoveredProgramme, bool]:
            try:
                return (
                    self._parse_detail(
                        programme, self.detail_fetcher(programme.source_url)
                    ),
                    False,
                )
            except Exception as exc:
                return (
                    replace(
                        programme,
                        deadline_text=(
                            "Programme found in UQ's official degree finder, but the detail "
                            f"page could not be fetched: {type(exc).__name__}: "
                            f"{str(exc)[:180]}"
                        ),
                        parse_status="no-deadline",
                    ),
                    True,
                )

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            results = list(executor.map(parse_one, values))
        detailed = [item for item, _failed in results]
        failure_count = sum(failed for _item, failed in results)
        if failure_count / len(values) > self.maximum_detail_failure_ratio:
            raise ParserZeroResultError(
                f"UQ detail retrieval failed for {failure_count}/{len(values)} "
                "programmes"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=detailed)

    def _parse_detail(
        self,
        programme: DiscoveredProgramme,
        html: str,
    ) -> DiscoveredProgramme:
        soup = BeautifulSoup(html, "html.parser")
        title = _page_title(soup) or programme.name
        _validate_detail_year(soup, self.target_intake_year)
        starts = _start_semesters(soup, self.target_intake_year)
        windows: list[DiscoveredWindow] = []
        excerpts: list[str] = []
        for section in soup.select("section[data-student-type]"):
            heading = _normalise_text(
                " ".join(h.get_text(" ", strip=True) for h in section.find_all("h3"))
            )
            section_text = _normalise_text(section.get_text(" ", strip=True))
            if "Important dates" not in heading:
                continue
            if "The closing date for this program is" not in section_text:
                continue
            category = section["data-student-type"]
            if category not in {"domestic", "international"}:
                continue
            excerpts.append(section_text)
            # Each list item must independently identify its term and date.
            # A field-specific cutoff cannot be applied to the whole degree.
            for item in section.find_all("li"):
                if item.find_parent("section") is not section:
                    continue
                sentence = _normalise_text(item.get_text(" ", strip=True))
                match = SEMESTER_DEADLINE.fullmatch(sentence)
                if match is None:
                    continue
                semester = f"Semester {match['semester']}"
                if starts is not None and (category, semester) not in starts:
                    continue
                year = self.target_intake_year
                if match["year_ref"].lower() == "previous year":
                    year -= 1
                deadline = date(year, datetime_month(match["month"]), int(match["day"]))
                windows.append(
                    DiscoveredWindow(
                        round=semester,
                        closes_at=deadline.isoformat(),
                        applicant_categories=[f"{category}-students"],
                        opens_at=None,
                        intake=f"{semester} {self.target_intake_year}",
                        source_url=programme.source_url,
                        opens_at_basis="missing",
                        deadline_evidence=DeadlineObservation(
                            basis="relative-year",
                            excerpt=sentence,
                            date_text=match["date"],
                            source_url=programme.source_url,
                        ),
                    )
                )
        return replace(
            programme,
            id=_programme_id(title, programme.source_url),
            name=title,
            policy_context={
                "offered": sorted(
                    f"{term} {self.target_intake_year} | {category}-students"
                    for category, term in starts
                ),
                "instructions": _policy_instructions(soup),
            }
            if starts
            else None,
            windows=_dedupe_windows(windows),
            deadline_text=" ".join(excerpts)[:1600]
            if excerpts
            else programme.deadline_text,
            parse_status="incomplete" if windows else "no-deadline",
        )


def _policy_instructions(soup: BeautifulSoup) -> str:
    """Keep study options and qualifications, ignoring changing prices and stories."""
    facts = []
    for tab in soup.select("a[data-tab-student-type]"):
        href = tab.get("href", "")
        panel = soup.find(id=href[1:]) if href.startswith("#") else None
        if panel:
            for label in panel.select("dt"):
                if label.get_text(strip=True) in {
                    "Duration",
                    "Start Semester",
                    "Location",
                }:
                    value = label.find_next_sibling("dd")
                    if value:
                        facts.append(
                            (
                                tab["data-tab-student-type"],
                                label.get_text(strip=True),
                                _normalise_text(value.get_text(" ", strip=True)),
                            )
                        )
    for section in soup.select("section[data-student-type]"):
        if any(
            h.get_text(strip=True)
            in {"Applying online", "Important dates", "Student visas"}
            for h in section.select("h2,h3")
        ):
            facts.append(
                (
                    section["data-student-type"],
                    _normalise_text(section.get_text(" ", strip=True)),
                )
            )
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def _finder_result_count(html: str) -> int:
    text = _normalise_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    match = re.search(r"\b\d+\s*-\s*\d+\s+of\s+(\d+)\s+results\b", text, re.I)
    if match is None:
        raise ParserZeroResultError("UQ degree finder lacked a result count")
    return int(match.group(1))


def _finder_programme_urls(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls = {
        str(link["href"]).split("?", 1)[0]
        for link in soup.select("a[href*='/study-options/programs/master-']")
    }
    return sorted(url if url.startswith("http") else f"{BASE_URL}{url}" for url in urls)


def datetime_month(value: str) -> int:
    import datetime as _datetime

    return _datetime.datetime.strptime(value.capitalize(), "%B").month


def _dedupe_windows(windows: list[DiscoveredWindow]) -> list[DiscoveredWindow]:
    seen: set[tuple[str, str, tuple[str, ...]]] = set()
    deduped: list[DiscoveredWindow] = []
    for window in windows:
        key = (window.round, window.closes_at, tuple(window.applicant_categories))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(window)
    return deduped


def _page_title(soup: BeautifulSoup) -> str | None:
    heading = soup.find("h1")
    if heading is not None:
        text = _normalise_text(heading.get_text(" ", strip=True))
        text = re.sub(r"\s*-\s*20\d{2}\s*$", "", text)
        if text:
            return text
    meta = soup.find("meta", property="og:title")
    if meta and meta.get("content"):
        return _normalise_text(str(meta["content"]).split(" - Study", 1)[0])
    return None


def _start_semesters(
    soup: BeautifulSoup, target_year: int
) -> set[tuple[str, str]] | None:
    # The query year alone may survive on a page for an older intake. Check
    # dates in the matching student tab when the course lists start semesters.
    tabs = soup.select("a[data-tab-student-type]")
    if not tabs:
        return None
    starts = set()
    for tab in tabs:
        href = tab.get("href", "")
        panel = soup.find(id=href[1:]) if href.startswith("#") else None
        if not panel:
            continue
        label = panel.find("dt", string="Start Semester")
        value = label.find_next_sibling() if label else None
        if value and value.name == "dd":
            for semester in re.findall(
                rf"(Semester [12]) \([^)]*\b{target_year}\)",
                _normalise_text(value.get_text(" ", strip=True)),
            ):
                starts.add((tab["data-tab-student-type"], semester))
    return starts


def _validate_detail_year(soup: BeautifulSoup, target_year: int) -> None:
    heading = soup.find("h1")
    years = set()
    if heading:
        years.update(re.findall(r"\b20\d{2}\b", heading.get_text(" ", strip=True)))
    for script in soup.select('script[data-drupal-selector="drupal-settings-json"]'):
        query = json.loads(script.get_text()).get("path", {}).get("currentQuery", {})
        if "year" in query:
            years.add(str(query["year"]))
    if years != {str(target_year)}:
        raise ValueError(f"UQ detail page did not confirm the {target_year} cycle")


def _fetch_uq_html(url: str) -> str:
    return fetch_page(
        url,
        user_agent=UQ_USER_AGENT,
        timeout=45,
        max_bytes=8_000_000,
        accept="text/html,application/xhtml+xml",
    ).body


def _programme_id(title: str, source_url: str) -> str:
    slug = urlparse(source_url).path.rstrip("/").split("/")[-1]
    code_match = re.search(r"-(\d+)$", slug)
    code = code_match.group(1) if code_match else ""
    base = re.sub(r"^Master of\s+", "", title, flags=re.I)
    suffix = f"-{code}" if code else ""
    return f"uq-{_slug(base)}-master{suffix}"


def _title_from_slug(slug: str) -> str:
    title = re.sub(r"-\d+$", "", slug)
    return " ".join(part.capitalize() for part in title.split("-"))


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _normalise_text(value: str) -> str:
    return " ".join(str(value).replace("\u00a0", " ").split())
