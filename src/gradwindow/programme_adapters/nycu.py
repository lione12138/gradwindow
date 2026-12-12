from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from io import BytesIO
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup
from pypdf import PdfReader

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .official_catalog import normalise, slug

CATALOG_URL = (
    "https://oia.nycu.edu.tw/oia/en/app/artwebsite/view?"
    "id=786&module=artwebsite&serno=aa792259-32d5-422d-b382-3171b79f64f3"
)
APPLICATION_URL = "https://oia.nycu.edu.tw/oia/en/app/folder/782"
_GUIDE_LINK_RE = re.compile(
    r"(?P<season>Fall|Spring) (?P<year>20\d{2}) Admission Guidelines for International Degree Students",
    re.I,
)
_GUIDE_COVER_RE = re.compile(
    r"Admission Guidelines for International Degree Students\s*\((Fall|Spring) (20\d{2})\)",
    re.I,
)
_INTAKE_ROW_RE = re.compile(r"^[ \t]*(Fall|Spring)\b", re.I | re.M)
_MASTER_ROW_RE = re.compile(
    r"^[ \t]*Master(?:['’]s)?(?:[ \t]+Program)?"
    r"(?=[ \t]*(?:$|\(|English-taught\b|Chinese\b))"
    r"(?:\s*\((?P<only>Fall|Spring) intake only\))?",
    re.I | re.M,
)
_WINDOW_RE = re.compile(
    r"Online application system starts.*?"
    r"(?P<start_month>[A-Z][a-z]+)\s+(?P<start_day>\d{1,2}),\s*"
    r"(?P<start_year>20\d{2}).*?"
    r"Online application deadline.*?"
    r"(?P<end_month>[A-Z][a-z]+)\s+(?P<end_day>\d{1,2}),\s*"
    r"(?P<end_year>20\d{2})",
    re.IGNORECASE | re.DOTALL,
)

PdfTextFetcher = Callable[[str], str]


class NYCUAdapter(BaseProgrammeAdapter):
    university_id = "national-yang-ming-chiao-tung-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, APPLICATION_URL)
    retrieval_method = "official-international-admissions-guide-pdf"
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "nycu-international-degree-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 55,
        pdf_text_fetcher: PdfTextFetcher | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.pdf_text_fetcher = pdf_text_fetcher or _fetch_pdf_text

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        season, year, guide_url = _latest_guide(fetcher(CATALOG_URL))
        intake = f"{season} {year}"
        guide_text = self.pdf_text_fetcher(guide_url)
        frontmatter = guide_text.split("\f", 10)
        cover = _GUIDE_COVER_RE.search(normalise(frontmatter[0]))
        if cover is None or (cover[1].title(), int(cover[2])) != (season, year):
            raise ValueError("NYCU guide cover does not match the official intake link")
        programmes = _programmes(guide_text, season, intake)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                f"NYCU guide contained {len(programmes)} {intake} master's routes; "
                f"expected at least {self.minimum_expected_programmes}"
            )
        opens_at, closes_at = _application_window(
            "\n".join(frontmatter[:10]), season, year
        )
        programmes.append(
            DiscoveredProgramme(
                id="nycu-international-degree-programmes",
                name="International degree-seeking programmes",
                degree_type="Master/Doctoral",
                faculty="Office of International Affairs",
                department="Office of International Affairs",
                source_url=CATALOG_URL,
                application_url=APPLICATION_URL,
                windows=[
                    DiscoveredWindow(
                        round="International degree admissions",
                        applicant_categories=["international-students"],
                        opens_at=opens_at,
                        closes_at=closes_at,
                        intake=intake,
                        source_url=CATALOG_URL,
                    )
                ],
                deadline_text=(
                    f"NYCU's official {intake} international admissions guide "
                    f"lists {opens_at} to {closes_at} for this application period."
                ),
                parse_status="parsed",
                retrieval_method=self.retrieval_method,
                evidence_quality="official-full-text",
            )
        )
        return DiscoveredCatalog(application_opens_at=opens_at, programmes=programmes)


def _latest_guide(html: str) -> tuple[str, int, str]:
    soup = BeautifulSoup(html, "html.parser")
    guides: dict[tuple[int, str], dict[str, str]] = {}
    for link in soup.select("a[href]"):
        match = _GUIDE_LINK_RE.search(normalise(link.get_text(" ", strip=True)))
        url = str(link.get("href", "")).strip()
        file_id = _google_drive_file_id(url)
        if match and file_id:
            key = (int(match["year"]), match["season"].title())
            guides.setdefault(key, {})[file_id] = url
    if not guides:
        raise ValueError(
            "NYCU programmes page did not link a dated international guide"
        )
    year, season = max(guides, key=lambda key: (key[0], key[1] == "Fall"))
    urls = guides[(year, season)]
    if len(urls) != 1:
        raise ValueError(
            "NYCU programmes page linked conflicting guides for one intake"
        )
    return season, year, next(iter(urls.values()))


def _programmes(text: str, season: str, intake: str) -> list[DiscoveredProgramme]:
    programmes: dict[str, DiscoveredProgramme] = {}
    for page_text in text.split("\f"):
        if "Intake Degree Program" not in page_text:
            continue
        table_text = page_text.split("Intake Degree Program", 1)[1]
        table_text = table_text.split("Application Regulations", 1)[0]
        if not _has_masters_intake(table_text, season):
            continue
        name = _page_heading(page_text.split("Intake Degree Program", 1)[0])
        if not name or (
            re.search(r"\b(?:Ph\.?D\.?|Doctoral)\b", name, re.IGNORECASE)
            and "Master" not in name
        ):
            continue
        programme_id = f"nycu-{slug(name)}-master"
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type="Master",
            faculty="National Yang Ming Chiao Tung University",
            department=name,
            source_url=CATALOG_URL,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                f"Programme is listed for {intake} in NYCU's official "
                "international admissions guide. Its shared application period "
                "is represented once at programme-group scope."
            ),
            parse_status="no-deadline",
            retrieval_method="official-international-admissions-guide-pdf",
            evidence_quality="official-full-text",
        )
    return sorted(programmes.values(), key=lambda item: item.name.casefold())


def _has_masters_intake(table: str, season: str) -> bool:
    blocks = _INTAKE_ROW_RE.split(table)
    intakes = set()
    for label, qualifications in zip(blocks[1::2], blocks[2::2], strict=True):
        intakes.add(label.title())
        if not qualifications.strip():
            continue
        master = _MASTER_ROW_RE.search(qualifications)
        if (
            master
            and season in intakes
            and (not master["only"] or master["only"].title() == season)
        ):
            return True
        intakes.clear()
    return False


def _page_heading(value: str) -> str:
    lines = [normalise(line) for line in value.splitlines() if normalise(line)]
    lines = [
        line
        for line in lines
        if not re.fullmatch(r"\d+", line)
        and "Campus】" not in line
        and not line.startswith("College of ")
        and line not in {"School of Law", "Industry Academia Innovation School"}
    ]
    return normalise(" ".join(lines))


def _application_window(text: str, season: str, year: int) -> tuple[str, str]:
    match = _WINDOW_RE.search(text)
    if match is None:
        raise ValueError("NYCU guide did not expose its exact application period")
    opens, closes = _date(match, "start"), _date(match, "end")
    intake_month = 9 if season == "Fall" else 2
    if not date(year - 1, 1, 1) <= opens <= closes < date(year, intake_month, 1):
        raise ValueError("NYCU application period does not match its named intake")
    return opens.isoformat(), closes.isoformat()


def _date(match: re.Match[str], prefix: str) -> date:
    value = (
        f"{match.group(f'{prefix}_month')} {match.group(f'{prefix}_day')} "
        f"{match.group(f'{prefix}_year')}"
    )
    return datetime.strptime(value, "%B %d %Y").date()


def _google_drive_file_id(url: str) -> str:
    parsed = urlparse(url)
    if parsed.hostname not in {"drive.google.com", "docs.google.com"}:
        return ""
    match = re.search(r"/file/d/([^/]+)", parsed.path)
    if match:
        return match.group(1)
    return parse_qs(parsed.query).get("id", [""])[0]


def _fetch_pdf_text(url: str) -> str:
    file_id = _google_drive_file_id(url)
    if not file_id:
        raise ValueError("NYCU guide was not an official-page-linked Google Drive file")
    download_url = (
        "https://drive.usercontent.google.com/download?"
        f"id={file_id}&export=download&confirm=t"
    )
    page = fetch_page(
        download_url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=60,
        max_bytes=5_000_000,
        accept="application/pdf,application/octet-stream,*/*;q=0.8",
    )
    if page.truncated or not page.raw_bytes.startswith(b"%PDF"):
        raise ValueError("NYCU guide did not return a bounded PDF")
    reader = PdfReader(BytesIO(page.raw_bytes))
    return "\f".join(pdf_page.extract_text() or "" for pdf_page in reader.pages)
