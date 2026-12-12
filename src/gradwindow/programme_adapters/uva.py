from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from ..io import read_json
from ..paths import PROGRAMS_PATH
from .base import BaseProgrammeAdapter, DiscoveredCatalog, DiscoveredProgramme, Fetcher

UNIVERSITY_ID = "the-university-of-amsterdam"
CATALOG_URL = "https://www.uva.nl/en/masters/masters-programmes"
APPLICATION_URL = (
    "https://www.uva.nl/en/education/admissions/applying-for-a-masters-programme"
)


class UvAAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (APPLICATION_URL,)

    def __init__(
        self,
        minimum_expected_programmes: int = 260,
        *,
        programmes_path: Path = PROGRAMS_PATH,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.programmes_path = programmes_path

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(self.catalog_url))
        try:
            application_text = fetcher(APPLICATION_URL)
        except FetchFailure as exc:
            warning = f"UvA application guide retrieval failed: {exc}"
        else:
            if "Every programme" in application_text:
                return catalog
            warning = "UvA programme-specific application policy was not recognised."
        catalog.warnings.append(
            {
                "reason": "APPLICATION_GUIDE_UNAVAILABLE",
                "message": warning,
                "sourceUrl": APPLICATION_URL,
            }
        )
        for programme in catalog.programmes:
            programme.application_url = programme.source_url
            programme.deadline_text = (
                "Programme verified in the official catalogue. The central "
                "application guide could not be verified; consult the programme "
                "page for application instructions. No dates are inferred."
            )
        return catalog

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        cards = {}
        for card in soup.select("article.programme-card"):
            title = card.select_one(".web-listitem__title")
            link = card.select_one("a.web-listitem__link[href]")
            if not title or not link:
                continue
            name = title.get_text(" ", strip=True)
            source_url = _official_url(str(link["href"]))
            # UvA lists this professional qualification beside its Master's degrees.
            if (
                not name
                or not source_url
                or _source_slug(source_url) == "advanced-professional-programme"
            ):
                continue
            cards[source_url] = name

        known = {
            item["id"]: item
            for item in read_json(self.programmes_path, default={}).get("programs", [])
            if item.get("universityId") == self.university_id
        }
        title_ids = {_programme_id(name, url) for url, name in cards.items()}
        route_counts = Counter(_source_slug(url) for url in cards)
        # Reserve unchanged IDs before matching renamed cards by their official URL slug.
        legacy_ids = defaultdict(set)
        for programme_id, item in known.items():
            source_url = _official_url(item.get("sourceUrl") or "")
            if programme_id not in title_ids and source_url:
                legacy_ids[_source_slug(source_url)].add(programme_id)

        programmes = {}
        for source_url, name in cards.items():
            programme_id = _programme_id(name, source_url)
            slug = _source_slug(source_url)
            matching_ids = legacy_ids.get(slug, set())
            if (
                programme_id not in known
                and route_counts[slug] == 1
                and len(matching_ids) == 1
            ):
                programme_id = next(iter(matching_ids))

            known_programme = known.get(programme_id, {})
            if programme_id in programmes:
                # Keep the published route when the catalogue lists a same-titled track and overview.
                legacy_url = known_programme.get("sourceUrl") or ""
                if slug != _legacy_route_slug(legacy_url):
                    continue
            faculty = known_programme.get("faculty") or "University of Amsterdam"
            programmes[programme_id] = DiscoveredProgramme(
                id=programme_id,
                name=name,
                degree_type=known_programme.get("degreeType") or "Master",
                faculty=faculty,
                department=known_programme.get("department") or faculty,
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text="UvA publishes programme-specific application procedures and deadlines, but no exact universal opening date is provided. No date is inferred.",
                parse_status="no-deadline",
                retrieval_method="official-catalogue-html",
                evidence_quality="official-full-text",
            )
        result = sorted(programmes.values(), key=lambda item: item.name)
        if len(result) < self.minimum_expected_programmes:
            raise ValueError(
                f"UvA catalogue contained {len(result)} master's programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=result)


def _official_url(value: str) -> str:
    if not value:
        return ""
    parts = urlsplit(urljoin(CATALOG_URL, value))
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or (host != "uva.nl" and not host.endswith(".uva.nl"))
        or parts.netloc.lower() != host
        or not parts.path.strip("/")
    ):
        return ""
    return parts._replace(query="", fragment="").geturl()


def _source_slug(url: str) -> str:
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")


def _legacy_route_slug(url: str) -> str:
    path = urlsplit(url).path.rstrip("/")
    if path.endswith(".html"):
        return _source_slug(path.rsplit("/", 1)[0])
    return _source_slug(url)


def _programme_id(name: str, url: str) -> str:
    if _source_slug(url) == "computer-science" and name in (
        "Computer Science (joint degree)",
        "Computer Science (joint degree UvA/VU)",
    ):
        return "uva-vu-computer-science-msc"
    return f"uva-{_slug(name)}-master"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
