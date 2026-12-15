from __future__ import annotations

import re
from datetime import datetime
from itertools import takewhile
from unicodedata import normalize

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)
from .official_catalog import normalise

CATALOG_URL = (
    "https://study.tongji.edu.cn/en/ADMISSION/Application_Information_Updates.htm"
)
APPLICATION_URL = "https://study-info.tongji.edu.cn/"
MAJOR_LIST_URL = (
    "https://study.tongji.edu.cn/en/ADMISSION/Master_Programs/Major_List.htm"
)
FALL_INTAKE = re.compile(r"Fall\s+(20\d{2})\s*\(August/September\)\s+admission", re.I)
INTAKE_HEADING = re.compile(r"(?:Fall|Spring)\s+20\d{2}\b", re.I)
GRADUATE_HEADING = "【Master's and Doctoral Program】"
ROUND_DATES = re.compile(
    r"(?P<funding>.+?\bself-funded):\s*"
    r"(?P<opens>[A-Z][a-z]+\s+\d{1,2},\s+20\d{2})\s*[-–—]\s*"
    r"(?P<closes>[A-Z][a-z]+\s+\d{1,2},\s+20\d{2})",
    re.I,
)
FIRST_ROUND = "Chinese Government Scholarship and first self-funded round"
SECOND_ROUND = "Tongji Excellence Scholarship, Shanghai Municipal Scholarship and self-funded round"
FIRST_FUNDING = re.compile(
    r"Chinese Government Scholarship\s*\(High-Level Postgraduate Program\)\s*and self-funded",
    re.I,
)
SECOND_FUNDING = re.compile(
    r"Tongji University International Student Excellence Scholarship\s*,\s*"
    r"Shanghai Municipal Government Scholarship and self-funded",
    re.I,
)


class TongjiAdapter(BaseProgrammeAdapter):
    university_id = "tongji-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL,)
    minimum_expected_programmes = 1
    catalogue_granularity = "admissions-route-level"
    catalogue_limitation_reason = (
        "Tongji publishes its international master's major list as an image and a "
        f"workbook requiring interactive verification ({MAJOR_LIST_URL}). "
        "The adapter monitors the shared international master's timeline while "
        "individual programmes and scholarship eligibility require separate review."
    )

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        lines = [
            normalise(node.get_text())
            for node in soup.select("h1, h2, h3, p")
            if node.get_text(strip=True)
        ]
        year, timeline = _graduate_timeline(lines)
        windows: dict[str, DiscoveredWindow] = {}
        for line in timeline:
            match = ROUND_DATES.fullmatch(normalize("NFKC", line))
            if match is None:
                continue
            funding = match.group("funding")
            if FIRST_FUNDING.fullmatch(funding):
                round_name = FIRST_ROUND
            elif SECOND_FUNDING.fullmatch(funding):
                round_name = SECOND_ROUND
            else:
                continue
            opens_at = datetime.strptime(match.group("opens"), "%B %d, %Y").date()
            closes_at = datetime.strptime(match.group("closes"), "%B %d, %Y").date()
            if (
                not year - 1 <= opens_at.year <= closes_at.year <= year
                or opens_at > closes_at
            ):
                raise ValueError(
                    f"Tongji's graduate application round is outside Fall {year}"
                )
            if round_name in windows:
                raise ValueError(
                    f"Tongji's graduate timeline lists duplicate dates for {round_name}"
                )
            windows[round_name] = DiscoveredWindow(
                round=round_name,
                intake=f"Fall {year}",
                applicant_categories=["international-students"],
                opens_at=opens_at.isoformat(),
                opens_at_basis="official",
                closes_at=closes_at.isoformat(),
                source_url=CATALOG_URL,
            )
        if windows.keys() != {FIRST_ROUND, SECOND_ROUND}:
            raise ValueError(
                "Tongji's graduate timeline lacks both official application rounds"
            )

        programme = DiscoveredProgramme(
            id="tongji-international-masters-admissions",
            name="International master's admissions",
            degree_type="Master",
            faculty="International Students Office",
            department="International master's programmes",
            source_url=CATALOG_URL,
            application_url=APPLICATION_URL,
            windows=[windows[FIRST_ROUND], windows[SECOND_ROUND]],
            deadline_text=(
                f"Tongji's official Fall {year} timeline publishes two rounds for "
                "international graduate applicants, applicable at the shared master's "
                "admissions scope. The first lists self-funded applicants and the Chinese "
                "Government Scholarship High-Level Postgraduate Program. The second lists "
                "self-funded applicants, the Shanghai Municipal Government Scholarship, "
                "and the Tongji University International Student Excellence Scholarship."
            ),
            parse_status="parsed",
            retrieval_method="official-international-graduate-application-timeline",
            evidence_quality="official-full-text",
        )
        return DiscoveredCatalog(
            application_opens_at=min(window.opens_at for window in windows.values()),
            programmes=[programme],
        )


def _graduate_timeline(lines: list[str]) -> tuple[int, list[str]]:
    year = None
    for index, line in enumerate(lines):
        intake = FALL_INTAKE.fullmatch(line)
        if INTAKE_HEADING.match(line):
            year = int(intake.group(1)) if intake else None
        if year is not None and line == GRADUATE_HEADING:
            return year, list(
                takewhile(
                    lambda item: (
                        not (
                            item.startswith("【")
                            or item.endswith(":")
                            or INTAKE_HEADING.match(item)
                        )
                    ),
                    lines[index + 1 :],
                )
            )
    raise ValueError("Tongji's current fall international graduate timeline is missing")
