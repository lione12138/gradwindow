from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import (
    CatalogEntry,
    OfficialCatalogAdapter,
    degree_from,
    entry,
    normalise,
)

CATALOG_URL = "https://www.reading.ac.uk/ready-to-study/study/postgraduate-study"
APPLICATION_URL = (
    "https://www.reading.ac.uk/ready-to-study/study/how-to-apply/masters-how-to-apply"
)
SUBJECT_PATH_RE = re.compile(
    r"/ready-to-study/study/(?:subject-area|\d{4})/[^/?#]+-pg/?$"
)
COURSE_PATH_RE = re.compile(
    r"/ready-to-study/study/(?:subject-area|\d{4})/[^/?#]+-pg/[^/?#]+/?$"
)
MASTER_NAME_RE = re.compile(
    r"^(?:MSc|MA|MBA|LLM|MRes|MEd|MEng|MFA|MPH|Master|The Henley (?:Flexible )?Executive MBA)\b",
    re.IGNORECASE,
)


class ReadingAdapter(OfficialCatalogAdapter):
    university_id = "university-of-reading"
    school_prefix = "reading"
    institution_name = "University of Reading"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (CATALOG_URL, APPLICATION_URL)
    minimum_expected_programmes = 90
    retrieval_method = "official-postgraduate-subject-directory"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        index_html = fetcher(CATALOG_URL)
        subject_urls = self.extract_subject_urls(index_html)
        entries: list[CatalogEntry] = []
        with ThreadPoolExecutor(max_workers=6) as executor:
            for html in executor.map(fetcher, subject_urls):
                entries.extend(self.extract_entries(html))
        fetcher(APPLICATION_URL)
        catalog = self._catalog(entries)

        def check(course: DiscoveredProgramme) -> str | None:
            if "/study/subject-area/" not in course.source_url:
                return None
            try:
                _check_dates(course, fetcher(course.source_url))
            except (FetchFailure, ValueError):
                course.parse_status = "needs-review"
                course.deadline_text = (
                    "Check Reading's programme page manually for application dates."
                )
                return course.id
            return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            failures = [key for key in pool.map(check, catalog.programmes) if key]
        if failures:
            catalog.diagnostics["detailFailedProgrammeIds"] = failures
        return catalog

    def extract_subject_urls(self, html: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        urls = {
            url
            for anchor in soup.select("a[href]")
            if (url := _study_link(str(anchor["href"]), SUBJECT_PATH_RE))
        }
        # The navigation contains both last year's and the current catalogue.
        current = {url for url in urls if "/study/subject-area/" in url}
        return sorted(current or urls)

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        soup = BeautifulSoup(html, "html.parser")
        entries: list[CatalogEntry] = []
        for anchor in soup.select("a[href]"):
            name = normalise(anchor.get_text(" ", strip=True))
            if not MASTER_NAME_RE.match(name) or "awaiting approval" in name.lower():
                continue
            source_url = _study_link(str(anchor["href"]), COURSE_PATH_RE)
            if not source_url:
                continue
            entries.append(
                entry(
                    name=name,
                    degree_type=degree_from(name),
                    source_url=source_url,
                    base_url=CATALOG_URL,
                )
            )
        return entries


def _study_link(href: str, pattern: re.Pattern[str]) -> str | None:
    url = urlsplit(urljoin(CATALOG_URL, href))
    if (
        url.netloc != "www.reading.ac.uk"
        or url.scheme != "https"
        or not pattern.fullmatch(url.path)
    ):
        return None
    return url._replace(query="", fragment="").geturl().rstrip("/")


def _check_dates(course: DiscoveredProgramme, html: str) -> None:
    soup = BeautifulSoup(html, "html.parser")
    text = normalise(soup.get_text(" ", strip=True))
    if re.search(r"Applications for entry in 20\d{2} are not yet open", text):
        course.deadline_text = "Reading has not yet opened applications for this course. Monitor the programme page."
        return
    # Henley also lists scholarships, document checks and advisory visa dates.
    # Only a named cohort's final application deadline is relevant.
    if course.degree_type == "MBA":
        for table in soup.select("table"):
            heading = table.find("th")
            if not heading:
                continue
            cohort = re.search(
                r"Executive MBA[^()]*\(([A-Z][a-z]+ (20\d{2}))\) cohort",
                normalise(heading.text),
            )
            if not cohort:
                continue
            for tr in table.select("tr"):
                cells = [normalise(td.text) for td in tr.select("td")]
                if (
                    len(cells) == 2
                    and cells[0] == "Final application deadline"
                    and cells[1].endswith(" " + cohort[2])
                ):
                    _deadline(course, cohort[1], cells[1], "Final application deadline")
    elif course.source_url.endswith("/msc-speech-and-language-therapy"):
        match = re.search(
            r"guarantee consideration for entry in ([A-Z][a-z]+ (20\d{2})), "
            r"a complete application must be received by [\d:]+(?:pm)? on (\d{1,2} [A-Z][a-z]+ \2)\.",
            text,
        )
        if match:
            _deadline(course, match[1], match[3], "Guaranteed consideration")
    elif "there is no specific deadline" in text.lower():
        course.deadline_text = "Rolling admissions until the programme is full. Recommended dates are not deadlines."


def _deadline(
    course: DiscoveredProgramme, intake: str, deadline: str, label: str
) -> None:
    closes = datetime.strptime(deadline, "%d %B %Y").date()
    if closes >= datetime.strptime(intake, "%B %Y").date():
        return
    window = DiscoveredWindow(
        round=label,
        intake=intake,
        closes_at=closes.isoformat(),
        opens_at_basis="missing",
        source_url=course.source_url,
    )
    if window not in course.windows:
        course.windows.append(window)
    course.parse_status = "incomplete"
    course.deadline_text = (
        f"{label} for {intake} entry is {deadline}. No exact opening date confirmed."
    )
