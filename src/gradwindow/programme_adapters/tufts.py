from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .base import (
    DiscoveredCatalog,
    DiscoveredProgramme,
    Fetcher,
)
from .official_catalog import CatalogEntry, OfficialCatalogAdapter, normalise, slug

CATALOG_URL = "https://www.tufts.edu/graduate-programs"
APPLICATION_URL = "https://www.tufts.edu/admissions/graduate"
DEADLINES_URL = "https://asegrad.tufts.edu/applying/application-deadlines"


@dataclass(frozen=True, slots=True)
class TuftsEntry(CatalogEntry):
    faculty: str


class TuftsAdapter(OfficialCatalogAdapter):
    university_id = "tufts-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    school_prefix = "tufts"
    institution_name = "Tufts University"
    window_watch_urls = (DEADLINES_URL,)
    retrieval_method = "official-paginated-graduate-programmes-directory"
    browser_fallback_limit = 2
    catalogue_limitation_reason = (
        "Tufts' university-wide directory supplies canonical identities. The "
        "central A&S/Engineering table lists recurring dates without cycle years. "
        "Final deadlines depend on visa status. Monitor the table until the intake "
        "and applicant scope are verified."
    )

    def __init__(
        self,
        minimum_expected_programmes: int = 93,
        minimum_expected_deadline_programmes: int = 50,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.minimum_expected_deadline_programmes = minimum_expected_deadline_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        entries: list[TuftsEntry] = []
        next_url: str | None = CATALOG_URL
        seen: set[str] = set()
        while next_url and next_url not in seen:
            seen.add(next_url)
            html = fetcher(next_url)
            entries.extend(self.extract_entries(html))
            next_url = _next_page_url(html, next_url)
        # A programme card can recur across adjacent directory pages.
        entries = list(dict.fromkeys(entries))
        if len(entries) < self.minimum_expected_programmes:
            raise ValueError(
                f"Tufts' catalogue contained {len(entries)} master's programmes; "
                f"expected at least {self.minimum_expected_programmes}"
            )

        deadline_document = fetcher(DEADLINES_URL)
        deadline_rows = _deadline_rows(deadline_document)
        link_counts = Counter(_source_key(item.source_url) for item in entries)
        matched_deadline_programmes = len(link_counts.keys() & deadline_rows.keys())
        if matched_deadline_programmes < self.minimum_expected_deadline_programmes:
            raise ValueError(
                "Tufts' central deadline table matched "
                f"{matched_deadline_programmes} master's programme(s); expected at "
                f"least {self.minimum_expected_deadline_programmes}"
            )

        evidence_hash = hashlib.sha256(deadline_document.encode()).hexdigest()
        programmes = []
        monitored = shared = 0
        for item in entries:
            key = _source_key(item.source_url)
            deadline_row = deadline_rows.get(key)
            programme_id = f"tufts-{slug(item.name)}-master"
            if deadline_row:
                # The table omits the cycle year. Keep the original qualifiers
                # (e.g. domestic only) and never infer an all-applicant window.
                if link_counts[key] > 1:
                    shared += 1
                    deadline_text = (
                        "Multiple programmes share this Tufts deadline link. "
                        "Verify the individual programme and cycle before use."
                    )
                else:
                    monitored += 1
                    terms = "; ".join(
                        f"{term}: {value}" for term, value in deadline_row.items()
                    )
                    deadline_text = (
                        "Tufts A&S/Engineering recurring deadlines. Verify the "
                        f"cycle year and visa restrictions before use. {terms}"
                    )
                parse_status = "incomplete"
                document_hash = evidence_hash
            else:
                deadline_text = (
                    "Programme found in Tufts' official university-wide directory. "
                    "No matching complete exact opening-and-closing window was "
                    "published in the checked central A&S/Engineering table."
                )
                parse_status = "no-deadline"
                document_hash = None
            programmes.append(
                DiscoveredProgramme(
                    id=programme_id,
                    name=item.name,
                    degree_type="Master",
                    faculty=item.faculty,
                    department=item.faculty,
                    source_url=item.source_url,
                    application_url=APPLICATION_URL,
                    windows=[],
                    deadline_text=deadline_text,
                    parse_status=parse_status,
                    retrieval_method=(
                        "official-directory-and-central-deadline-table"
                        if deadline_row
                        else self.retrieval_method
                    ),
                    evidence_quality="official-full-text",
                    evidence_document_hash=document_hash,
                )
            )
        programmes.sort(key=lambda item: item.name.casefold())
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=programmes,
            diagnostics={
                "deadlineMonitorProgrammes": monitored,
                "sharedDeadlineLinkProgrammes": shared,
            },
        )

    def extract_entries(self, html: str) -> list[TuftsEntry]:
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for card in soup.select("article.node--type-program"):
            title = card.select_one("h4.program--title")
            degree = card.select_one(".program--degree")
            school = card.select_one(".icon-program--schools")
            link = card.select_one("a.program--cta[href]")
            if title is None or degree is None or link is None:
                continue
            degree_text = normalise(degree.get_text(" ", strip=True))
            label = normalise(title.get_text(" ", strip=True))
            if "master" not in degree_text.casefold() or re.search(
                r"\s+-\s+Doctorate$", label, re.I
            ):
                continue
            name = re.sub(
                r"\s+-\s+Master(?:'s|’s)(?: and Doctorate)?$", "", label
            ).strip()
            rows.append(
                TuftsEntry(
                    name=name,
                    degree_type="Master",
                    source_url=_canonical_source_url(
                        urljoin(CATALOG_URL, str(link["href"]))
                    ),
                    faculty=(
                        normalise(school.get_text(" ", strip=True))
                        if school
                        else self.institution_name
                    ),
                )
            )
        return rows


def _next_page_url(html: str, current_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    link = soup.select_one('a[rel~="next"][href]')
    return urljoin(current_url, str(link["href"])) if link else None


def _deadline_rows(document: str) -> dict[str, dict[str, str]]:
    soup = BeautifulSoup(document, "html.parser")
    rows = {}
    for table in soup.select("table"):
        headers = [
            normalise(cell.get_text(" ", strip=True))
            for cell in table.select("thead th")
        ]
        if headers[:4] != ["Program", "Fall", "Spring", "Summer"]:
            continue
        for row in table.select("tbody tr"):
            cells = row.find_all(["th", "td"], recursive=False)
            link = cells[0].find("a", href=True) if cells else None
            if len(cells) != len(headers) or link is None:
                continue
            source_url = urljoin(DEADLINES_URL, str(link["href"]))
            if "master" not in urlparse(source_url).path.casefold():
                continue
            rows[_source_key(source_url)] = {
                header: normalise(cell.get_text(" ", strip=True))
                for header, cell in zip(headers[1:], cells[1:], strict=True)
                if normalise(cell.get_text(" ", strip=True)).casefold() != "n/a"
            }
    return rows


def _canonical_source_url(value: str) -> str:
    value = re.split(r"[?&]utm_", value, maxsplit=1, flags=re.I)[0]
    parsed = urlparse(value)
    return parsed._replace(
        scheme="https",
        query="",
        fragment="",
        path=parsed.path.rstrip("/"),
    ).geturl()


def _source_key(value: str) -> str:
    parsed = urlparse(_canonical_source_url(value))
    return f"{(parsed.hostname or '').casefold()}{parsed.path.casefold()}"
