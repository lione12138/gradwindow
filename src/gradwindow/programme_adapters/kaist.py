from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from bs4 import BeautifulSoup

from ..http_client import FetchedPage
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)

UNIVERSITY_ID = "kaist"
CATALOG_URL = "https://admission.kaist.ac.kr/intl-graduate/Discover/ExplorePrograms"
TIMELINE_URL = "https://admission.kaist.ac.kr/intl-graduate/Admission/YearlyTimelines"
APPLICATION_URL = "https://admission.kaist.ac.kr/intl-graduate/Admission/Apply"
_TITLE = "KAIST International Graduate Admission"
_PERIOD = re.compile(
    r"(Spring|Fall) (\d{4}) Entry: *([A-Z][a-z]+ \d{1,2}) *[–-] *"
    r"([A-Z][a-z]+ \d{1,2}), (\d{4})"
)


def _timeline(html: str) -> dict[str, tuple[str, str, str]]:
    """Read dated entries only within the international graduate list, never GKS."""
    soup = BeautifulSoup(html, "html.parser")
    periods = {}
    for group in soup.select("li > b + ul"):
        heading = group.find_previous_sibling("b")
        if heading.get_text(" ", strip=True) != _TITLE:
            continue
        for node in group.find_all("li", recursive=False):
            text = " ".join(node.get_text(" ", strip=True).split())
            if not re.match(r"(?:Spring|Fall) \d{4}\b", text):
                continue
            match = _PERIOD.fullmatch(text)
            if not match:
                raise ValueError(
                    "KAIST timeline lacks an unambiguous application period"
                )
            season, entry_year, start, end, year = match.groups()
            intake = f"{season} {entry_year}"
            opens = datetime.strptime(f"{start}, {year}", "%B %d, %Y").date()
            closes = datetime.strptime(f"{end}, {year}", "%B %d, %Y").date()
            if (
                intake in periods
                or int(year) != int(entry_year) - (1 if season == "Spring" else 0)
                or opens >= closes
            ):
                raise ValueError(
                    f"KAIST {intake} timeline is ambiguous or inconsistent"
                )
            periods[intake] = (opens.isoformat(), closes.isoformat(), text)
    return periods


def monitored_timeline(page: FetchedPage, records: list[dict]) -> dict[str, dict]:
    """Verify existing routes without assuming every degree admits in every cycle."""
    if (
        page.status_code != 200
        or page.final_url != TIMELINE_URL
        or page.truncated
        or page.bytes_read != len(page.raw_bytes)
        or page.content_type.split(";")[0].strip().lower() != "text/html"
    ):
        raise ValueError("Expected a complete KAIST international graduate timeline")
    periods = _timeline(page.body)
    contexts = {}
    for record in records:
        intake = record.get("intake")
        period = periods.get(intake)
        if (
            not period
            or record.get("universityId") != UNIVERSITY_ID
            or record.get("scopeType") != "programme"
            or record.get("sourceUrl") != TIMELINE_URL
            or record.get("applicationUrl") != APPLICATION_URL
            or record.get("applicantCategories") != ["international-students"]
            or record.get("round")
            != (
                "Spring admission"
                if intake.startswith("Spring ")
                else "International graduate application"
            )
            or record.get("deadlineSemantics", "on") != "on"
            or (record.get("opensAt"), record.get("closesAt")) != period[:2]
        ):
            raise ValueError(
                "KAIST international graduate application route or dates changed"
            )
        # The page prints the year only at the end of the range. Retain the
        # source wording and label the ISO endpoints decoded from that row.
        excerpt = f"{_TITLE} … {period[2]} (ISO dates: {period[0]} to {period[1]})"
        contexts[record["id"]] = {
            "contentSelector": "li > b + ul > li",
            "excerpt": excerpt,
            "matchedText": period[2],
            "matchedTextBefore": _TITLE,
            "matchedTextAfter": "",
        }
    return contexts


class KAISTAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Spring 2027"
    application_opens_at_basis = "official"
    replace_pending_candidates = True

    def __init__(self, minimum_expected_programmes: int = 34) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        period = _timeline(fetcher(TIMELINE_URL)).get(self.intake)
        if not period:
            raise ValueError("KAIST Spring 2027 timeline lacks exact dates")
        return self._parse(fetcher(CATALOG_URL), period[0], period[1])

    def _parse(self, html: str, opens_at: str, closes_at: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        programmes = []
        for title in soup.select("h5.h-accordion-tit"):
            container = title.find_parent("li")
            if container is None or "Master's" not in container.get_text(
                " ", strip=True
            ):
                continue
            name_node = title.find("span")
            name = " ".join((name_node or title).stripped_strings)
            heading = title.find_previous("h4")
            faculty = " ".join(heading.stripped_strings) if heading else "KAIST"
            source_link = title.select_one("a[href]")
            source_url = (
                str(source_link.get("href"))
                if source_link and "kaist.ac.kr" in str(source_link.get("href"))
                else CATALOG_URL
            )
            programmes.append(
                DiscoveredProgramme(
                    id=f"kaist-{_slug(name)}-master",
                    name=f"{name} Master's",
                    degree_type="Master",
                    faculty=faculty,
                    department=name,
                    source_url=source_url,
                    application_url=APPLICATION_URL,
                    windows=[
                        DiscoveredWindow(
                            round="Spring admission",
                            opens_at=opens_at,
                            closes_at=closes_at,
                            intake=self.intake,
                            applicant_categories=["international-students"],
                            source_url=TIMELINE_URL,
                        )
                    ],
                    deadline_text="KAIST's official international graduate timeline publishes the exact Spring 2027 application period.",
                    parse_status="parsed",
                    retrieval_method="official-programme-directory",
                    evidence_quality="official-full-text",
                )
            )
        programmes.sort(key=lambda item: item.name)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                f"KAIST catalogue contained {len(programmes)} master's programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
