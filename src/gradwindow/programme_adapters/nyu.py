from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    Fetcher,
)
from .official_catalog import normalise, slug

CATALOG_URL = "https://bulletins.nyu.edu/programs/"
APPLICATION_URL = "https://www.nyu.edu/admissions/graduate-admissions.html"
FACULTY_BY_BULLETIN_SECTION = {
    "abu-dhabi": "Abu Dhabi",
    "arts": "Tisch",
    "arts-science": "Arts & Science",
    "business": "Stern",
    "culture-education-human-development": "Steinhardt",
    "dentistry": "Dentistry",
    "engineering": "Tandon",
    "global-public-health": "Global Public Health",
    "individualized-study": "Gallatin",
    "law": "Law",
    "medicine-grossman": "Grossman",
    "nursing": "Nursing",
    "professional-studies": "SPS",
    "public-service": "Wagner",
    "social-work": "Social Work",
}
GRADUATE_DEGREES = {
    "LLM",
    "MA",
    "MAT",
    "MBA",
    "MFA",
    "MHA",
    "MM",
    "MPA",
    "MPH",
    "MPS",
    "MS",
    "MS/MA",
    "MS/MS",
    "MSL",
    "MSW",
    "MUP",
}
COMBINED_DEGREES = {"BFA/MS", "BS/MS"}
DRAMA_THERAPY_ALTERNATE_PATH = (
    "/graduate/culture-education-human-development/programs/"
    "drama-therapy-alternate-licensure-ma/"
)
PEDIATRIC_NURSING_URL = (
    "https://nursing.nyu.edu/academics/masters/masters-tracks/pediatrics-primary-acute"
)
PEDIATRIC_NURSING_NAME = "Pediatrics Nurse Practitioner Primary Care/Acute Care"
PEDIATRIC_NURSING_ID = (
    "nyu-nursing-pediatrics-nurse-practitioner-primary-care-acute-care-ms"
)


class NYUAdapter(BaseProgrammeAdapter):
    university_id = "new-york-university-nyu"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL,)
    minimum_expected_programmes = 225

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(CATALOG_URL))
        if any(p.faculty == "Nursing" for p in catalog.programmes) and not any(
            p.id == PEDIATRIC_NURSING_ID for p in catalog.programmes
        ):
            programme = _pediatric_nursing_programme(fetcher)
            if programme is not None:
                catalog.programmes.append(programme)
                catalog.programmes.sort(key=lambda p: p.id)
        return catalog

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        programmes: dict[str, DiscoveredProgramme] = {}
        for item in soup.select("li.item"):
            link = item.select_one("a[href]")
            title = item.select_one(".item-container .title")
            if link is None or title is None:
                continue
            keywords = [
                normalise(keyword.get_text(" ", strip=True))
                for keyword in item.select(".item-container .keyword")
            ]
            name = normalise(title.get_text(" ", strip=True))
            source_url = urljoin(CATALOG_URL, str(link.get("href", "")))
            if not name or not source_url.startswith("https://bulletins.nyu.edu/"):
                continue
            path = urlsplit(source_url).path
            if path == DRAMA_THERAPY_ALTERNATE_PATH:
                # Steinhardt lists both licensure tracks under a single MA title.
                continue
            classification = _card_classification(name, path, keywords)
            if classification is None:
                continue
            degree_type, faculty = classification
            programme_id = f"nyu-{slug(faculty)}-{slug(name)}"
            programmes[programme_id] = DiscoveredProgramme(
                id=programme_id,
                name=name,
                degree_type=degree_type,
                faculty=faculty,
                department=faculty,
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    "NYU's official university-wide Program Finder classifies this "
                    f"as a graduate master's route in {faculty}. Admissions are "
                    "managed by the relevant NYU school and no complete universal "
                    "exact opening-and-closing pair is published, so no dates are "
                    "inferred."
                ),
                parse_status="no-deadline",
                retrieval_method="official-nyu-program-finder",
                evidence_quality="official-full-text",
            )

        result = sorted(programmes.values(), key=lambda programme: programme.id)
        if len(result) < self.minimum_expected_programmes:
            raise ValueError(
                "NYU's official Program Finder contained "
                f"{len(result)} master's routes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=result)


def _card_classification(
    name: str, path: str, keywords: list[str]
) -> tuple[str, str] | None:
    if keywords:
        if "Masters" not in keywords or "Graduate" not in keywords:
            return None
        graduate_index = keywords.index("Graduate")
        faculty = (
            keywords[graduate_index + 1]
            if graduate_index + 1 < len(keywords)
            else "New York University"
        )
        return keywords[0], faculty

    # The Bulletin still identifies the school and degree on untagged cards.
    parts = path.strip("/").split("/")
    degree = re.search(r" \(([^()]+)\)$", name)
    if len(parts) != 4 or parts[2] != "programs" or degree is None:
        return None
    level, section = parts[:2]
    faculty = FACULTY_BY_BULLETIN_SECTION.get(section)
    degree_type = degree[1]
    allowed_degrees = {
        "graduate": GRADUATE_DEGREES,
        "undergraduate": COMBINED_DEGREES,
    }.get(level, ())
    if faculty is None or degree_type not in allowed_degrees:
        return None
    return degree_type, faculty


def _pediatric_nursing_programme(fetcher: Fetcher) -> DiscoveredProgramme | None:
    # The School of Nursing still lists this track after its Bulletin URL disappeared.
    try:
        html = fetcher(PEDIATRIC_NURSING_URL)
    except FetchFailure:
        return None
    main = BeautifulSoup(html, "html.parser").find("main")
    heading = main.find("h1") if main else None
    if (
        main is None
        or heading is None
        or normalise(heading.get_text(" ", strip=True)) != PEDIATRIC_NURSING_NAME
        or "students graduate with an ms degree"
        not in normalise(main.get_text(" ", strip=True)).casefold()
    ):
        return None
    return DiscoveredProgramme(
        id=PEDIATRIC_NURSING_ID,
        name=f"{PEDIATRIC_NURSING_NAME} (MS)",
        degree_type="MS",
        faculty="Nursing",
        department="Nursing",
        source_url=PEDIATRIC_NURSING_URL,
        application_url=APPLICATION_URL,
        windows=[],
        deadline_text=(
            "NYU Nursing confirms this track awards an MS. The official track page "
            "does not publish an exact opening and closing pair."
        ),
        parse_status="no-deadline",
        retrieval_method="official-nyu-nursing-masters-track",
        evidence_quality="official-full-text",
    )
