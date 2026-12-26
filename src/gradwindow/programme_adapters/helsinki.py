from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredWindow, Fetcher
from .official_catalog import CatalogEntry, OfficialCatalogAdapter, entry

CATALOG_URL = "https://www.helsinki.fi/sitemap.xml"
APPLICATION_URL = "https://www.helsinki.fi/en/admissions-and-education/apply-bachelors-and-masters-programmes/apply-international-masters-programmes"
INTERNATIONAL_PROGRAMMES_URL = (
    f"{APPLICATION_URL}/explore-our-international-masters-programmes"
)
PATH_RE = re.compile(r"^/en/degree-programmes/[^/]+-masters-programme/?$")
APPLICATION_PERIOD_RE = re.compile(
    r"studies starting in autumn (?P<intake>20\d{2}) is from\s+"
    r"(?P<opens_day>\d{1,2})\s+to\s+(?P<closes_day>\d{1,2})\s+"
    r"Jan(?:uary)?\s+(?P<year>20\d{2})\b",
    re.I,
)
SEPARATE_APPLICATION_RE = re.compile(
    r"For applicants applying through the University of Helsinki\*?, "
    r"the application period for studies starting in autumn (20\d{2}) is from "
    r"(\d{1,2} January 20\d{2}) to (\d{1,2} January 20\d{2})\b",
    re.I,
)
LOCAL_TIME = r"(\d{2} Jan 20\d{2}) at (?:[01]\d|2[0-3]):[0-5]\d \(UTC\+02:00\)"
DETAIL_PERIOD_RE = re.compile(
    rf"Application period Begins: {LOCAL_TIME} Ends: {LOCAL_TIME}"
)


class HelsinkiAdapter(OfficialCatalogAdapter):
    university_id = "university-of-helsinki"
    school_prefix = "helsinki"
    institution_name = "University of Helsinki"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (APPLICATION_URL, INTERNATIONAL_PROGRAMMES_URL)
    minimum_expected_programmes = 40
    minimum_expected_international_programmes = 30
    retrieval_method = "official-sitemap"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        sitemap_urls = _locations(fetcher(CATALOG_URL))
        entries = []
        for sitemap_url in sitemap_urls:
            if not _official_url(sitemap_url):
                raise ValueError("Helsinki sitemap contains an unexpected host")
            entries.extend(self.extract_entries(fetcher(sitemap_url)))
        international_document = fetcher(INTERNATIONAL_PROGRAMMES_URL)
        application_document = fetcher(APPLICATION_URL)
        international_urls = _international_programme_urls(international_document)
        if len(international_urls) < self.minimum_expected_international_programmes:
            raise ValueError(
                "Helsinki's official list only contained "
                f"{len(international_urls)} International Master's programmes; "
                f"expected at least {self.minimum_expected_international_programmes}"
            )

        catalog = self._catalog(entries)
        programme_by_url = {
            _canonical_url(programme.source_url): programme
            for programme in catalog.programmes
        }
        unmatched_urls = sorted(international_urls.keys() - programme_by_url.keys())
        if unmatched_urls:
            raise ValueError(
                "Helsinki's International Master's list did not match the sitemap "
                f"catalogue: {unmatched_urls[:3]}"
            )

        period = _application_period(application_document)
        listed = _calendar_periods(international_document)
        if listed and listed != {period}:
            raise ValueError(
                "Helsinki international and central dates are inconsistent"
            )
        opens_at, closes_at, intake_year = period
        with ThreadPoolExecutor(max_workers=4) as executor:
            checks = {
                url: executor.submit(_detail_period, fetcher, url, link, period)
                for url, link in sorted(international_urls.items())
            }
        failed = []
        for source_url, check in checks.items():
            programme = programme_by_url[source_url]
            evidence, digest, error = check.result()
            if error:
                programme.parse_status = "incomplete"
                programme.deadline_text = (
                    "The programme application period could not be verified "
                    "against Helsinki's international calendar."
                )
                failed.append(programme.id)
                catalog.warnings.append(
                    {
                        "reason": error,
                        "sourceUrl": source_url,
                        "message": programme.deadline_text,
                        "failedProgrammeIds": [programme.id],
                    }
                )
                continue
            opening, closing = evidence.split(" Ends: ")
            programme.windows = [
                DiscoveredWindow(
                    round="International Master's application period",
                    opens_at=opens_at,
                    closes_at=closes_at,
                    intake=f"Autumn {intake_year}",
                    source_url=source_url,
                    opens_at_basis="official",
                    opening_evidence=opening,
                    closing_evidence=f"Ends: {closing}",
                )
            ]
            programme.deadline_text = evidence
            programme.parse_status = "parsed"
            programme.retrieval_method = "official-sitemap-and-programme-page"
            programme.evidence_document_hash = digest
            programme.admission_route = "direct-master"
        if failed:
            catalog.diagnostics["detailFailedProgrammeIds"] = sorted(failed)
        self.intake = f"Autumn {intake_year}"
        return catalog

    def extract_entries(self, xml: str) -> list[CatalogEntry]:
        entries = []
        for source_url in _locations(xml):
            path = urlparse(source_url).path
            if not _official_url(source_url) or not PATH_RE.fullmatch(path):
                continue
            name = path.rstrip("/").split("/")[-1].removesuffix("-masters-programme")
            entries.append(
                entry(
                    name=f"Master's Programme in {name.replace('-', ' ').title()}",
                    degree_type="Master",
                    source_url=_canonical_url(source_url),
                    base_url=CATALOG_URL,
                )
            )
        return entries


def _locations(xml: str) -> list[str]:
    return [
        node.text
        for node in ET.fromstring(xml).iter()
        if node.tag.endswith("loc") and node.text
    ]


def _official_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.netloc == "www.helsinki.fi"


def _international_programme_urls(document: str) -> dict[str, str]:
    # Parse only directory links. An arbitrary URL in a script or a child
    # page about an unrelated subject is not proof of route membership.
    soup = BeautifulSoup(document, "html.parser")
    for section in soup.select("header, nav, footer"):
        section.decompose()
    links = [a["ds-href"] for a in soup.select("ds-link-with-arrow[ds-href]")]
    for node in soup.select("hy-link-list[data-items]"):
        for item in json.loads(node["data-items"]):
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                links.append(item["url"])
    result = {}
    for href in links:
        url = urljoin(CATALOG_URL, href)
        if not _official_url(url):
            continue
        target = _canonical_url(url)
        programme = target.removesuffix("/admissions")
        if PATH_RE.fullmatch(urlparse(programme).path):
            # A separate admissions link requires an additional route check.
            if programme not in result or target != programme:
                result[programme] = target
    return result


def _calendar_periods(document: str) -> set[tuple[str, str, int]]:
    text = " ".join(BeautifulSoup(document, "html.parser").get_text(" ").split())
    periods = set()
    for match in APPLICATION_PERIOD_RE.findall(text):
        intake, start, end, year = map(int, match)
        if intake != year or start >= end:
            raise ValueError("Helsinki's central application period is inconsistent")
        opens_at = datetime(year, 1, start).date().isoformat()
        closes_at = datetime(year, 1, end).date().isoformat()
        periods.add((opens_at, closes_at, intake))
    return periods


def _application_period(document: str) -> tuple[str, str, int]:
    periods = _calendar_periods(document)
    if not periods:
        raise ValueError(
            "Helsinki's central page did not contain an exact application period"
        )
    if len(periods) != 1:
        raise ValueError("Helsinki's central application periods are inconsistent")
    return periods.pop()


def _detail_period(
    fetcher: Fetcher, url: str, link: str, period: tuple[str, str, int]
) -> tuple[str, str, str]:
    try:
        document = fetcher(url)
        separate = fetcher(link) if link != url else None
    except Exception:
        return "", "", "TRANSPORT_ERROR"
    if not document or (link != url and not separate):
        return "", "", "TRANSPORT_ERROR"
    invalid = ("", "", "PARSER_ERROR")
    soup = BeautifulSoup(document, "html.parser")
    canonical = soup.select('link[rel="canonical"][href]')
    if len(canonical) != 1 or _canonical_url(canonical[0]["href"]) != url:
        return invalid
    periods = []
    for box in soup.select(".degree-programme__factbox--date__item"):
        text = " ".join(box.get_text(" ", strip=True).split())
        if text.startswith("Application period"):
            periods.append(text)
    if len(periods) != 1 or not (match := DETAIL_PERIOD_RE.fullmatch(periods[0])):
        return invalid
    # Compare both dates to the validated January calendar. Keep the actual
    # times and offsets verbatim for the evidence and the local cutoff.
    start, end, year = period
    if match.groups() != (f"{start[-2:]} Jan {year}", f"{end[-2:]} Jan {year}"):
        return invalid
    if separate is not None:
        text = " ".join(BeautifulSoup(separate, "html.parser").get_text(" ").split())
        expected = (
            str(year),
            f"{int(start[-2:])} January {year}",
            f"{int(end[-2:])} January {year}",
        )
        if SEPARATE_APPLICATION_RE.findall(text) != [expected]:
            return invalid
    return periods[0], hashlib.sha256(document.encode()).hexdigest(), ""


def _canonical_url(value: str) -> str:
    parsed = urlparse(value)
    return parsed._replace(
        query="",
        fragment="",
        path=parsed.path.rstrip("/"),
    ).geturl()
