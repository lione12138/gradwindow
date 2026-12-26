from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from ..io import read_json
from ..paths import APPLICATIONS_PATH, OPS_DIR
from .base import BaseProgrammeAdapter, DiscoveredCatalog, DiscoveredProgramme
from .detail_queue import CatalogueCheckpoint

UNIVERSITY_ID = "ucl-university-college-london"
CATALOG_URL = "https://www.ucl.ac.uk/study/prospective-students/graduate/courses"
# A same-day review of 137 pages needs about 20 runs at eight reserved
# slots per day, with fewer slots when rebuilding the weekly directory.
_RECHECK_AFTER = timedelta(days=7)

_COURSE_PATH_PREFIX = "/prospective-students/graduate/taught-degrees/"
_CATALOG_REFERER = "https://www.ucl.ac.uk/study/prospective-students/graduate"
_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/139.0.0.0 Safari/537.36"
)
_DEGREE_RE = re.compile(
    r"\s+(?P<degree>MA \(International\)|MClinDent|MArch|MRes|MASc|MPlan|"
    r"MSc|MPA|MBA|MFA|MPH|MLA|LLM|MA|MS)$"
)
_EXISTING_IDS = {
    "advanced-materials-science-msc": "ucl-advanced-materials-science-msc",
    "computer-graphics-vision-and-imaging-msc": (
        "ucl-computer-graphics-vision-imaging-msc"
    ),
    "computer-science-msc": "ucl-computer-science-msc",
    "data-science-and-machine-learning-msc": ("ucl-data-science-machine-learning-msc"),
    "data-science-msc": "ucl-data-science-msc",
    "machine-learning-msc": "ucl-machine-learning-msc",
    "medical-robotics-and-artificial-intelligence-msc": (
        "ucl-medical-robotics-artificial-intelligence-msc"
    ),
    "robotics-and-artificial-intelligence-msc": (
        "ucl-robotics-artificial-intelligence-msc"
    ),
    "scientific-and-data-intensive-computing-msc": (
        "ucl-scientific-data-intensive-computing-msc"
    ),
    "software-systems-engineering-msc": "ucl-software-systems-engineering-msc",
}

CatalogFallbackFetcher = Callable[[str], str]

# Explicit former-name pairs on https://www.ucl.ac.uk/ioe/courses/graduate-taught
# reviewed 2026-10-11. These override IDs from earlier unreviewed snapshots.
REVIEWED_IOE_IDENTITIES = {
    "Citizenship Education MA": "ucl-education-citizenship-ma",
    "Educational Assessment MA": "ucl-education-assessment-ma",
    "Geography Education MA": "ucl-education-geography-ma",
    "History Education MA": "ucl-education-history-ma",
    "Science Education MA": "ucl-education-science-ma",
    "Educational Leadership MA": "ucl-educational-leadership-service-ma",
    "Education, Conflict, Emergencies and Peace MA": (
        "ucl-education-and-international-development-conflict-emergencies-and-peace-cep-ma"
    ),
    "Social Policy and Evidence Synthesis MSc": "ucl-social-policy-evidence-synthesis-msc",
    "Social Policy and Research Methods MSc": "ucl-social-policy-research-methods-msc",
}


# Reviewed against official old/current course pages on 2026-10-12 through 2026-10-14.
# Evidence and scope are documented in docs/ucl-discovery.md.
REVIEWED_COURSE_IDENTITIES = {
    "Crime Science with Policing MSc": "ucl-policing-msc",
    "Advanced Clinical Practice: Critical Care Practitioner MSc": (
        "ucl-advanced-critical-care-practice-msc"
    ),
    "East European History MA": "ucl-history-ssees-ma",
    "Modern European Studies MA": "ucl-european-studies-modern-european-studies-ma",
    "Urban and Spatial Data Science MSc": "ucl-urban-spatial-science-msc",
    # Clinical placement and curriculum, not the word "Advanced", identify these routes.
    "Advanced Musculoskeletal Physiotherapy MSc": (
        "ucl-physiotherapy-studies-musculoskeletal-msc"
    ),
    "Advanced Musculoskeletal Physiotherapy Clinical Practice MSc": (
        "ucl-advanced-physiotherapy-musculoskeletal-msc"
    ),
    "Advanced Paediatric Physiotherapy Clinical Practice MSc": (
        "ucl-advanced-physiotherapy-paediatrics-msc"
    ),
    "Development Policy and Planning MSc": "ucl-development-administration-and-planning-msc",
    "Linguistics (Phonology) MA": "ucl-linguistics-specialisation-phonology-ma",
    "Linguistics (Syntax) MA": "ucl-linguistics-specialisation-syntax-ma",
    "Teaching of English to Speakers of Other Languages: Pre-Service MA": (
        "ucl-teaching-english-speakers-other-languages-tesol-pre-service-ma"
    ),
    "Teaching of English to Speakers of Other Languages (In-Service) MA": (
        "ucl-teaching-english-speakers-other-languages-tesol-service-ma"
    ),
    "Civil Engineering (Integrated Design) MSc": (
        "ucl-civil-engineering-integrated-design-msc"
    ),
    "Crime Science with Serious and Organised Crime MSc": (
        "ucl-crime-science-serious-organised-crime-msc"
    ),
    "Translation and Technology (Interpreting) MSc": (
        "ucl-translation-and-technology-interpreting-msc"
    ),
    "Energy Systems and Data Analytics MSc": "ucl-energy-systems-and-data-analytics-esda-msc",
    "Public Health MPH": "ucl-master-public-health-mph",
    "Manufacturing with Innovation and Entrepreneurship MSc": (
        "ucl-manufacturing-innovation-and-enterprise-msc"
    ),
}
REVIEWED_PROGRAMME_IDENTITIES = {
    **REVIEWED_IOE_IDENTITIES,
    **REVIEWED_COURSE_IDENTITIES,
}


def programme_name_key(name: str) -> str:
    """Match typography and degree placement, never fuzzy semantic renames."""
    tokens = re.findall(r"\w+", name.casefold().replace("&", " and "))
    degrees = {
        "msc",
        "ma",
        "mres",
        "march",
        "mclindent",
        "mph",
        "mpa",
        "mfa",
        "masc",
        "mplan",
        "mba",
        "llm",
        "ms",
        "mla",
        "mphil",
    }
    if tokens and tokens[0] in degrees:
        tokens = tokens[1:] + tokens[:1]
    return " ".join(tokens)


def _recheck_priority(state: dict, today: date) -> dict[str, date]:
    """Schedule before the 30-day expiry, using the oldest uncovered cohort."""
    from ..verified_sources import load_checks, ucl_evidence

    checks = load_checks(OPS_DIR / "window-source-checks.json")
    priority: dict[str, date] = {}
    for record in read_json(APPLICATIONS_PATH)["applications"]:
        if (
            record["universityId"] != UNIVERSITY_ID
            or record["closesAt"] < today.isoformat()
        ):
            continue
        url = record["sourceUrl"]
        evidence = ucl_evidence(record, state, checks.get(record["id"]), today)
        checked = date.min
        if evidence:
            stamp = datetime.fromisoformat(evidence[1].replace("Z", "+00:00"))
            checked = stamp.astimezone(timezone.utc).date()
        if checked <= today - _RECHECK_AFTER:
            priority[url] = min(priority.get(url, checked), checked)
    return priority


class UCLAdapter(BaseProgrammeAdapter):
    """Discover UCL master's courses from its official taught-course finder."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    uses_shared_detail_queue = True
    # Up to 40 directory pages plus a separate five-detail slice on refresh days.
    browser_fallback_limit = 45
    window_watch_urls = (CATALOG_URL,)

    def __init__(
        self,
        minimum_expected_courses: int = 550,
        minimum_expected_programmes: int = 500,
        blocked_catalog_fetcher: CatalogFallbackFetcher | None = None,
        detail_refresh_budget: int = 24,
        detail_programme_ids: set[str] | None = None,
        catalogue_max_age_days: int = 7,
    ) -> None:
        self.minimum_expected_courses = minimum_expected_courses
        self.minimum_expected_programmes = minimum_expected_programmes
        self.blocked_catalog_fetcher = blocked_catalog_fetcher or _fetch_with_curl
        self.previous_ids: dict[str, str] = {}
        self.detail_refresh_budget = max(0, min(detail_refresh_budget, 24))
        self.detail_monitor: dict = {}
        self.detail_priority: dict[str, date] = {}
        self.detail_programme_ids = detail_programme_ids
        self.catalogue_max_age_days = catalogue_max_age_days
        self.previous_adapter_state: dict = {}

    def prepare_discovery(self, previous_state: dict) -> None:
        self.previous_adapter_state = previous_state.get("adapterState", {})
        self.detail_monitor = previous_state.get("adapterState", {}).get(
            "detailMonitor", {}
        )
        self.detail_priority = (
            _recheck_priority(previous_state, datetime.now(timezone.utc).date())
            if self.detail_refresh_budget and self.detail_programme_ids is None
            else {}
        )
        names: dict[str, list[str]] = {}
        for programme_id, item in previous_state.get("programmes", {}).items():
            names.setdefault(
                programme_name_key(_normalise(item.get("name"))), []
            ).append(programme_id)
        self.previous_ids = {
            name: ids[0] for name, ids in names.items() if name and len(ids) == 1
        }

    def parse_catalog_from_fetcher(self, fetcher) -> DiscoveredCatalog:
        from .ucl_detail import monitor_details

        checkpoint = CatalogueCheckpoint(
            self.previous_adapter_state.get("catalogueCheckpoint", {}),
            key=f"ucl-directory-v1:{self.minimum_expected_courses}:{self.minimum_expected_programmes}",
            max_age_days=self.catalogue_max_age_days,
        )
        catalog = checkpoint.load(lambda: self._discover_directory(fetcher))
        # The legacy directory has no current option/intake contract.
        if catalog.diagnostics.get("catalogueVersion") == "current-course-feed":
            monitor_details(
                catalog,
                fetcher,
                self.detail_monitor,
                budget=(
                    self.detail_refresh_budget
                    if checkpoint.reused
                    else min(self.detail_refresh_budget, 5)
                ),
                programme_ids=self.detail_programme_ids,
                queue_state=self.previous_adapter_state.get("detailQueue", {}),
                priority=self.detail_priority,
            )
        checkpoint.attach(catalog)
        return catalog

    def _discover_directory(self, fetcher) -> DiscoveredCatalog:
        try:
            html = fetcher(CATALOG_URL)
        except FetchFailure as exc:
            if exc.kind != "blocked":
                raise
            html = self.blocked_catalog_fetcher(CATALOG_URL)
        if "course-feed-listing-view__result-count" in html:
            from .ucl_current import discover_current_catalogue

            catalog = discover_current_catalogue(
                html,
                fetcher,
                previous_ids=self.previous_ids,
                minimum_courses=self.minimum_expected_courses,
                minimum_programmes=self.minimum_expected_programmes,
            )
            catalog.diagnostics["catalogueVersion"] = "current-course-feed"
            return catalog
        return self.parse_catalog(html)

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("#programme-data-content .result-item")
        result_count = _result_count(soup)
        if (
            result_count < self.minimum_expected_courses
            or len(cards) < self.minimum_expected_courses
        ):
            raise ValueError(
                "UCL official catalogue only contained "
                f"{min(result_count, len(cards))} taught courses; expected at least "
                f"{self.minimum_expected_courses}"
            )
        programmes = [
            programme
            for card in cards
            if (programme := _programme_from_card(card)) is not None
        ]
        programmes = sorted(programmes, key=lambda item: item.id)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "UCL official catalogue only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        if len({programme.id for programme in programmes}) != len(programmes):
            raise ValueError("UCL official catalogue generated duplicate programme IDs")
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=programmes,
            diagnostics={
                "catalogueComplete": True,
                "detailSucceededProgrammeIds": [],
                "detailFailedProgrammeIds": [],
                "detailUnvisitedProgrammeIds": [p.id for p in programmes],
            },
        )


def _result_count(soup: BeautifulSoup) -> int:
    counter = soup.select_one("#programme-data-content .search-results__result-counter")
    match = re.search(r"Showing\s+(?P<count>\d+)\s+courses", _normalise(counter))
    return int(match.group("count")) if match else 0


def _programme_from_card(card) -> DiscoveredProgramme | None:
    link = card.select_one("a[href]")
    if link is None:
        return None
    name = _normalise(link.get_text(" ", strip=True))
    degree_match = _DEGREE_RE.search(name)
    if degree_match is None:
        return None
    url = str(link.get("href", ""))
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "www.ucl.ac.uk"
        or not parsed.path.startswith(_COURSE_PATH_PREFIX)
    ):
        raise ValueError(f"UCL catalogue contained a non-official course URL: {url}")
    course_slug = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    affiliation = card.select_one(".search-results__dept")
    faculty, department = _faculty_and_department(_normalise(affiliation))
    return DiscoveredProgramme(
        id=_EXISTING_IDS.get(course_slug, f"ucl-{course_slug}"),
        name=name,
        degree_type=degree_match.group("degree"),
        faculty=faculty,
        department=department,
        source_url=url,
        application_url=url,
        windows=[],
        deadline_text=(
            "UCL's official taught-course finder confirms this master's course. "
            "Application periods are programme-specific and require checking the "
            "course page for the target intake; no date was inferred from the catalogue."
        ),
        parse_status="no-deadline",
        retrieval_method="official-central-taught-course-catalogue-html",
        evidence_quality="official-full-text",
    )


def _faculty_and_department(value: str) -> tuple[str, str]:
    values = [part.strip() for part in value.split("|", 1)]
    faculty = values[0] if values else ""
    department = values[1] if len(values) == 2 else faculty
    if not faculty:
        raise ValueError("UCL course card did not identify its faculty")
    return faculty, department


def _fetch_with_curl(url: str) -> str:
    executable = shutil.which("curl")
    if executable is None:
        raise ValueError("UCL blocked direct access and curl is unavailable")
    result = subprocess.run(
        [
            executable,
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--max-time",
            "45",
            "--referer",
            _CATALOG_REFERER,
            "--header",
            "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "--header",
            "Accept-Language: en-GB,en;q=0.9",
            "--user-agent",
            _BROWSER_USER_AGENT,
            url,
        ],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"UCL catalogue curl fallback failed: {error}")
    if len(result.stdout) > 2_000_000:
        raise ValueError("UCL catalogue exceeded the download limit")
    html = result.stdout.decode("utf-8", errors="replace")
    if "Just a moment" in html or not any(
        marker in html
        for marker in (
            'id="programme-data-content"',
            "course-feed-listing-view__result-count",
        )
    ):
        raise ValueError("UCL catalogue fallback returned a challenge page")
    return html


def _normalise(value: object) -> str:
    if hasattr(value, "get_text"):
        value = value.get_text(" ", strip=True)
    return " ".join(str(value or "").replace("\xa0", " ").split())
