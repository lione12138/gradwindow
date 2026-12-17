from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin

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

CATALOG_URL = (
    "https://www.bath.ac.uk/courses/postgraduate-2027/taught-postgraduate-courses/"
)
TIMELINE_URL = "https://www.bath.ac.uk/corporate-information/taught-postgraduate-admissions-timeline/"
APPLICATION_URL = (
    "https://www.bath.ac.uk/guides/applying-for-a-taught-postgraduate-course/"
)
PATH_RE = re.compile(re.escape(CATALOG_URL) + r"([a-z0-9-]+)/?")
# Older catalogue IDs for these titles point to the online course.
ONLINE_IDS = {
    "msc-computer-science",
    "msc-artificial-intelligence",
    "msc-engineering-business-management",
    "msc-business-analytics",
}


def _route_name(name: str, path: str) -> str:
    if path.endswith("-with-professional-placement"):
        return name + " with professional placement"
    if "-part-time" in path and "distance-learning" not in path:
        return name + " (part-time)"
    if path in ONLINE_IDS:
        return name + " (on campus)"
    if path.endswith("politics-policy-and-society-euromasters"):
        return name + " (Politics, Policy and Society)"
    return name


def _date(text: str) -> str | None:
    try:
        return datetime.strptime(text, "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def _opening(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    headings = [normalise(h.get_text(" ", strip=True)) for h in soup.select("h1,h2,h3")]
    for month, day, label in zip(headings, headings[1:], headings[2:], strict=False):
        if (
            label == "Online applications open for courses starting in 2027"
            and month.endswith(" 2026")
            and day.endswith(" " + month[:-5])
        ):
            return _date(day + " 2026")
    return None


def _read_course(course: DiscoveredProgramme, html: str, opening: str | None) -> None:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.select_one(".page-subheading")
    if not heading or not normalise(heading.get_text(" ")).endswith(
        "starting in September 2027"
    ):
        return
    apply = soup.select_one(
        'a[href^="https://samis.bath.ac.uk/urd/sits.urd/run/siw_ipp_lgn.login?process=siw_ipp_app&"]'
    )
    if not apply:
        return
    course.application_url = apply["href"]
    dates: dict[str, set[str | None]] = {}
    for row in soup.select("li.row"):
        cells = row.find_all("div", recursive=False)
        if len(cells) != 2:
            continue
        label = normalise(cells[0].get_text(" "))
        text = normalise(" ".join(cells[1].find_all(string=True, recursive=False)))
        dates.setdefault(label, set()).add(_date(text))
    notes = []
    for group, category in [
        ("Home", "domestic-students"),
        ("Overseas", "international-students"),
    ]:
        deadlines = dates.get(f"{group} application deadline", set())
        if len(deadlines) != 1:
            continue
        deadline = next(iter(deadlines))
        if not deadline or not "2027-01-01" <= deadline < "2027-09-01":
            continue
        course.windows.append(
            DiscoveredWindow(
                round="Main",
                intake="September 2027",
                closes_at=deadline,
                applicant_categories=[category],
                opens_at=opening,
                opens_at_basis="official" if opening else "missing",
                source_url=course.source_url,
            )
        )
        notes.append(f"{group} application deadline {deadline}.")
    if course.windows:
        course.parse_status = "parsed" if opening else "incomplete"
        course.deadline_text = (
            " ".join(notes)
            + f" Taught postgraduate applications open {opening or 'date unconfirmed'} ({TIMELINE_URL}). Courses may close early if full."
        )


class BathAdapter(OfficialCatalogAdapter):
    university_id = "university-of-bath"
    school_prefix = "bath"
    institution_name = "University of Bath"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (APPLICATION_URL, TIMELINE_URL)
    minimum_expected_programmes = 75

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        catalog = super().parse_catalog(html)
        for course in catalog.programmes:
            if course.source_url.endswith("/msc-computer-science/"):
                course.id = "bath-computer-science-msc"
            if "-online-" in course.source_url:
                course.name += " (online)"
                course.deadline_text = "Bath Online has separate application dates. Monitor the online course page."
        return catalog

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(CATALOG_URL))
        opening = _opening(fetcher(TIMELINE_URL))

        def check(course: DiscoveredProgramme) -> str | None:
            if "-online-" in course.source_url:
                return None
            try:
                _read_course(course, fetcher(course.source_url), opening)
            except (FetchFailure, ValueError):
                course.parse_status = "needs-review"
                course.deadline_text = "Course detail unavailable. Check the official Bath application dates manually."
                return course.id
            return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            failures = [key for key in pool.map(check, catalog.programmes) if key]
        if failures:
            catalog.diagnostics["detailFailedProgrammeIds"] = failures
        return catalog

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        soup = BeautifulSoup(html, "html.parser")
        entries = []
        for link in soup.find_all("a", href=True):
            url = urljoin(CATALOG_URL, link["href"])
            match = PATH_RE.fullmatch(url)
            if not match:
                continue
            name = link.get_text(" ", strip=True).split(" – ", 1)[0]
            if degree_from(name, default="") == "":
                continue
            entries.append(
                entry(
                    name=_route_name(name, match[1]),
                    degree_type="MBA" if name.endswith(" MBA") else degree_from(name),
                    source_url=url.rstrip("/") + "/",
                    base_url=CATALOG_URL,
                )
            )
        return entries
