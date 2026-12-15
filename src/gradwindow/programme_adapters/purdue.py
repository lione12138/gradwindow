from __future__ import annotations

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, Fetcher
from .official_catalog import CatalogEntry, OfficialCatalogAdapter, entry, normalise

CATALOG_URL = "https://www.purdue.edu/academics/ogsps/program-search/"
APPLICATION_URL = "https://www.purdue.edu/academics/ogsps/admissions/how-to-apply/"
CONSUMER_SCIENCE = "Consumer Science"
CONSUMER_SCIENCE_URL = (
    "https://hhs.purdue.edu/graduate-programs/consumer-science-graduate-program/"
)
PHARMACY_FELLOWSHIP = "Health Services, Outcomes, and Policy"
PHARMACY_FELLOWSHIP_URL = (
    "https://www.phpr.purdue.edu/fellowships/community-practice-research/"
    "community-practice-research-fellowshipms-health-services-outcomes-and-policy"
)


class PurdueAdapter(OfficialCatalogAdapter):
    university_id = "purdue-university"
    school_prefix = "purdue"
    institution_name = "Purdue University"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (APPLICATION_URL,)
    # Complete official directory checked 2026-10-05: 122 cards, 118 distinct
    # master's names. Art and Design, Art, and Performance need separate review.
    minimum_expected_programmes = 118
    retrieval_method = "official-main-campus-graduate-program-directory"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        entries = self.extract_entries(fetcher(CATALOG_URL))
        fetcher(APPLICATION_URL)
        names = {catalog_entry.name for catalog_entry in entries}
        if CONSUMER_SCIENCE not in names and _confirms_consumer_concentration(
            fetcher(CONSUMER_SCIENCE_URL)
        ):
            entries.append(
                CatalogEntry(CONSUMER_SCIENCE, "Master", CONSUMER_SCIENCE_URL)
            )
        if PHARMACY_FELLOWSHIP not in names and _confirms_pharmacy_fellowship(
            fetcher(PHARMACY_FELLOWSHIP_URL)
        ):
            entries.append(
                CatalogEntry(PHARMACY_FELLOWSHIP, "Master", PHARMACY_FELLOWSHIP_URL)
            )
        catalog = self._catalog(entries)
        for programme in catalog.programmes:
            if programme.source_url == CONSUMER_SCIENCE_URL:
                programme.retrieval_method = "official-consumer-science-school-page"
                programme.deadline_text = (
                    "For Fall 2027, apply to Hospitality and Tourism Management "
                    "and identify Consumer Science as the intended concentration "
                    "in the academic statement of purpose."
                )
            elif programme.source_url == PHARMACY_FELLOWSHIP_URL:
                programme.application_url = PHARMACY_FELLOWSHIP_URL
                programme.admission_route = "restricted-master"
                programme.retrieval_method = (
                    "official-pharmacy-practice-fellowship-page"
                )
                programme.deadline_text = (
                    "The Community Practice Research Fellowship awards this MS. "
                    "Applicants need Indiana pharmacist licensure or eligibility, "
                    "and a PGY1 community-based pharmacy residency or one year of "
                    "pharmacist experience."
                )
        return catalog

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        soup = BeautifulSoup(html, "html.parser")
        entries = []
        for card in soup.select(".program-card"):
            categories = card.get("data-category", "")
            level = card.select_one(".degree_level-label")
            heading = card.select_one("h2")
            source = card.select_one(
                'a[href*="purdue.edu/academics/ogsps/admissions/gradrequirements/"]'
            )
            if (
                "west-lafayette" not in categories
                or level is None
                or "Masters" not in level.get_text(" ", strip=True)
            ):
                continue
            if heading is None or not heading.get_text(strip=True) or source is None:
                raise ValueError(
                    "Purdue master's card is missing title or admissions URL"
                )
            entries.append(
                entry(
                    name=heading.get_text(" ", strip=True),
                    degree_type="Master",
                    source_url=source["href"],
                    base_url=CATALOG_URL,
                )
            )
        return entries


def _confirms_consumer_concentration(html: str) -> bool:
    text = normalise(
        BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    ).casefold()
    return all(
        phrase in text
        for phrase in (
            "beginning in fall 2027, consumer science will become a concentration",
            "please apply to hospitality and tourism management",
            "master of science program",
        )
    )


def _confirms_pharmacy_fellowship(html: str) -> bool:
    text = normalise(
        BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    ).casefold()
    return all(
        phrase in text
        for phrase in (
            "community practice research fellowship/m.s. in health services, outcomes, and policy",
            "completion of m.s. in health services, outcomes, and policy",
            "licensed or eligible for pharmacist licensure in the state of indiana",
            "community-based pharmacy residency or have at least one year of experience",
        )
    )
