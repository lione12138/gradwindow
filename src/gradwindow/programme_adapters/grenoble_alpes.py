from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import CatalogEntry, OfficialCatalogAdapter, normalise

_MASTER_ROOT = (
    "https://formations.univ-grenoble-alpes.fr/fr/offre-de-formation/master-XB"
)
CATALOG_URL = _MASTER_ROOT + ".html"
APPLICATION_URL = (
    "https://etudier.univ-grenoble-alpes.fr/candidater-et-vous-inscrire/"
    "candidature/la-procedure-a-suivre-selon-votre-situation/"
)
MON_MASTER_NOTICE_URL = (
    "https://www.univ-grenoble-alpes.fr/actualites/a-la-une/formation/"
    "prets-pour-la-suite-de-vos-etudes-en-2027-candidatez-en-master-a-l-uga--"
    "1180260.kjsp?RH=1769597289674"
)


def _mon_master_windows(html: str) -> list[DiscoveredWindow]:
    soup = BeautifulSoup(html, "html.parser")
    text = normalise(soup.get_text(" ", strip=True)).casefold()
    heading = soup.find(
        "h3", string=re.compile(r"Calendrier des candidatures 20\d{2}$")
    )
    if (
        not heading
        or "monmaster.gouv.fr" not in text
        or "1 re année de master" not in text
    ):
        raise ValueError("Grenoble Alpes's M1 Mon Master calendar is missing")
    year = int(heading.get_text(strip=True)[-4:])
    calendar = heading.find_next_sibling()
    if not calendar or calendar.name != "ul":
        raise ValueError("Grenoble Alpes's Mon Master dates are missing")
    rows = [
        normalise(item.get_text(" ", strip=True)).casefold()
        for item in calendar.find_all("li", recursive=False)
    ]

    def window(label: str, start: date, end: date) -> DiscoveredWindow:
        if end < start:
            raise ValueError("Invalid Mon Master submission interval")
        return DiscoveredWindow(
            round=label,
            applicant_categories=["mon-master-eligible"],
            intake=f"Autumn {year}",
            opens_at=start.isoformat(),
            closes_at=end.isoformat(),
            opens_at_basis="official",
            source_url=MON_MASTER_NOTICE_URL,
        )

    main = re.compile(
        rf"du (\d{{1,2}}) février au (\d{{1,2}}) mars {year} : dépôt des candidatures"
    )
    # Only the nested submission interval is open for applications, not the
    # entire complementary phase through July (review and admissions).
    extra = re.compile(
        rf"du (\d{{1,2}}) juin au \d{{1,2}} juillet {year} - phase complémentaire : "
        r"dépôt de nouvelles candidatures [^:]+: du (\d{1,2}) au (\d{1,2}) juin\b"
    )
    matches = [m for row in rows if (m := main.fullmatch(row))]
    if len(matches) != 1:
        raise ValueError("Grenoble Alpes's Mon Master submission dates are ambiguous")
    start, end = map(int, matches[0].groups())
    windows = [
        window(
            "Main Mon Master application phase",
            date(year, 2, start),
            date(year, 3, end),
        )
    ]
    for row in rows:
        if match := extra.match(row):
            phase_start, start, end = map(int, match.groups())
            if start < phase_start or len(windows) > 1:
                raise ValueError("Invalid complementary Mon Master submission dates")
            windows.append(
                window(
                    "Complementary Mon Master applications for participating programmes",
                    date(year, 6, start),
                    date(year, 6, end),
                )
            )
    return windows


class GrenobleAlpesAdapter(OfficialCatalogAdapter):
    university_id = "universite-grenoble-alpes"
    school_prefix = "grenoble-alpes"
    institution_name = "Université Grenoble Alpes"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    minimum_expected_programmes = 70
    window_watch_urls = (CATALOG_URL, APPLICATION_URL, MON_MASTER_NOTICE_URL)
    retrieval_method = "official-french-master-mentions-catalogue"
    catalogue_limitation_reason = (
        "UGA lists master's mentions. The Mon Master calendar applies only to "
        "eligible M1 applicants. M2, Études en France and eCandidat routes "
        "require separate programme or country calendars."
    )

    def __init__(self, minimum_expected_programmes: int = 70) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(CATALOG_URL))
        guidance = normalise(
            BeautifulSoup(fetcher(APPLICATION_URL), "html.parser").get_text(
                " ", strip=True
            )
        ).casefold()
        _, _, masters = guidance.partition("candidater en master")
        first, _, second = masters.partition("en deuxième année")
        if (
            not all(key in first for key in ("en première année", "mon master", "pef"))
            or "ecandidat" not in second
        ):
            raise ValueError("Grenoble Alpes's official application routing is missing")
        # The current catalogue added acronyms to these two existing mentions.
        for row in catalog.programmes:
            if row.source_url.endswith(("-IBC9TA4H.html", "-KD5KYZL1.html")):
                row.id = re.sub(r"-(lea|sgb)-master$", "-master", row.id)
        catalog.programmes.append(
            DiscoveredProgramme(
                id="grenoble-alpes-mon-master-admissions",
                name="First-year national master's applications (Mon Master)",
                degree_type="Master",
                faculty=self.institution_name,
                department="Mon Master admissions route",
                source_url=MON_MASTER_NOTICE_URL,
                application_url="https://monmaster.gouv.fr/",
                windows=_mon_master_windows(fetcher(MON_MASTER_NOTICE_URL)),
                deadline_text=self.catalogue_limitation_reason,
                parse_status="parsed",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return catalog

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        soup = BeautifulSoup(html, "html.parser")
        entries: list[CatalogEntry] = []
        for link in soup.select("a[href]"):
            label = normalise(link.get_text(" ", strip=True))
            if not label.casefold().startswith("master "):
                continue
            source_url = urljoin(CATALOG_URL, str(link["href"]))
            if not re.fullmatch(
                re.escape(_MASTER_ROOT) + r"/master-[^/?#]+\.html", source_url
            ):
                continue
            entries.append(
                CatalogEntry(
                    name=re.sub(r"^Master\s+", "", label, flags=re.I),
                    degree_type="Master",
                    source_url=source_url,
                )
            )
        return entries
