from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, Fetcher
from .official_catalog import (
    CatalogEntry,
    OfficialCatalogAdapter,
    degree_from,
    normalise,
)

CATALOG_URL = "https://graduate.dartmouth.edu/admissions/programs"
APPLICATION_URL = "https://graduate.dartmouth.edu/admissions/applying-dartmouth"
GEISEL_CATALOG_URL = "https://geiselmed.dartmouth.edu/admissions-info/"
GEISEL_APPLICATION_URL = "https://healthsciences.dartmouth.edu/education/admissions"
# These are the Geisel degrees formerly listed in Guarini's catalogue.
GEISEL_MS_NAMES = {
    "Epidemiology",
    "Health Data Science",
    "Healthcare Research",
    "Implementation Science",
    "Medical Informatics",
}
MASTER_HEADINGS = {
    "master of fine arts": "MFA",
    "master's programs (ms and ma)": "Master",
    "master's programs (geisel based ms)": "MS",
    "professional degrees": "Master",
}


class DartmouthAdapter(OfficialCatalogAdapter):
    university_id = "dartmouth-college"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    school_prefix = "dartmouth"
    institution_name = "Dartmouth College"
    minimum_expected_programmes = 14
    catalogue_status = "partial"
    window_watch_urls = (CATALOG_URL, APPLICATION_URL)
    retrieval_method = "official-guarini-and-geisel-programmes-list"
    catalogue_limitation_reason = (
        "The Guarini and Geisel admissions pages cover the tracked master's "
        "programmes, but not every professional degree offered independently by "
        "Dartmouth's other schools. Their application guides do not "
        "provide programme-specific exact opening and closing dates."
    )

    def __init__(self, minimum_expected_programmes: int = 14) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        guarini_html = fetcher(CATALOG_URL)
        geisel_entries = _geisel_ms_entries(fetcher(GEISEL_CATALOG_URL))
        catalog = self._catalog([*self.extract_entries(guarini_html), *geisel_entries])
        admissions = normalise(
            BeautifulSoup(fetcher(APPLICATION_URL), "html.parser").get_text(
                " ", strip=True
            )
        ).casefold()
        if not (
            re.search(r"fall 20\d{2} will open in september", admissions)
            or (
                "applying to dartmouth" in admissions
                and "application requirements vary by program" in admissions
            )
        ):
            raise ValueError("Dartmouth's application guide was not recognised")
        geisel_names = {entry.name for entry in geisel_entries}
        chemistry_is_restricted = any(
            normalise(row.get_text(" ", strip=True)).casefold()
            == "chemistry 4+1 program"
            for row in BeautifulSoup(guarini_html, "html.parser").select("li")
        )
        for programme in catalog.programmes:
            if programme.degree_type == "MS" and programme.name in geisel_names:
                programme.application_url = GEISEL_APPLICATION_URL
            if programme.id == "dartmouth-chemistry-master" and chemistry_is_restricted:
                programme.admission_route = "restricted-master"
                programme.deadline_text = (
                    "Guarini lists Chemistry as a 4+1 master's route for Dartmouth "
                    "undergraduates. No exact application window was found."
                )
        return catalog

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for heading in soup.select("h2"):
            heading_text = normalise(heading.get_text(" ", strip=True)).casefold()
            default_degree = MASTER_HEADINGS.get(heading_text)
            if default_degree is None:
                continue
            listing = heading.find_next_sibling("div")
            if listing is None:
                continue
            for link in listing.select("a[href]"):
                name = normalise(link.get_text(" ", strip=True))
                degree_type = degree_from(name, default=default_degree)
                rows.append(
                    CatalogEntry(
                        name=name,
                        degree_type=degree_type,
                        source_url=urljoin(CATALOG_URL, str(link["href"])),
                    )
                )
        return rows


def _geisel_ms_entries(html: str) -> list[CatalogEntry]:
    soup = BeautifulSoup(html, "html.parser")
    rows: dict[str, CatalogEntry] = {}
    for menu_link in soup.select(f'a[href="{GEISEL_APPLICATION_URL}"]'):
        if (
            normalise(menu_link.get_text(" ", strip=True))
            != "Health Sciences Masters Programs"
        ):
            continue
        listing = menu_link.find_next_sibling("ul")
        if listing is None:
            continue
        for link in listing.select("a[href]"):
            label = normalise(link.get_text(" ", strip=True))
            name = label.removeprefix("MS in ").split(" (", 1)[0]
            source_url = str(link["href"])
            if (
                label.startswith("MS in ")
                and name in GEISEL_MS_NAMES
                and urlsplit(source_url).netloc == "healthsciences.dartmouth.edu"
            ):
                rows[name] = CatalogEntry(name, "MS", source_url)
    return list(rows.values())
