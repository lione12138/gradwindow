from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "university-of-british-columbia"
CATALOG_URL = "https://www.grad.ubc.ca/prospective-students/graduate-degree-programs"
APPLICATION_URL = (
    "https://www.grad.ubc.ca/prospective-students/application-admission/apply-online"
)
EXISTING_CS_ID = "ubc-computer-science-msc"

_DATE_TEXT = r"\d{1,2} [A-Z][a-z]+ 20\d{2}"
_INTAKE_RE = re.compile(r"(?P<intake>[A-Z][a-z]+ 20\d{2}) Intake")
_OPEN_RE = re.compile(rf"Application Open Date (?P<date>{_DATE_TEXT})")
_CANADIAN_RE = re.compile(
    rf"Canadian Applicants? (?:Application )?Deadline (?P<date>{_DATE_TEXT})"
)
_INTERNATIONAL_RE = re.compile(
    rf"International Applicants? (?:Application )?Deadline (?P<date>{_DATE_TEXT})"
)


class UBCAdapter(BaseProgrammeAdapter):
    """Discover UBC Vancouver master's programmes and exact application windows."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = True

    def __init__(
        self,
        minimum_expected_programmes: int = 220,
        maximum_expected_programmes: int = 250,
        minimum_intake_year: int = 2027,
        detail_workers: int = 10,
        maximum_detail_failures: int = 5,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.minimum_intake_year = minimum_intake_year
        self.detail_workers = detail_workers
        self.maximum_detail_failures = maximum_detail_failures

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        programmes = []
        for page in range(10):
            page_programmes = _catalogue_programmes(fetcher(_catalogue_page_url(page)))
            if not page_programmes:
                break
            programmes.extend(page_programmes)
        programmes = sorted(programmes, key=lambda item: item.id)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "UBC's official catalogue only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        if len(programmes) > self.maximum_expected_programmes:
            raise ValueError(
                "UBC's official catalogue unexpectedly contained "
                f"{len(programmes)} master's programmes; expected at most "
                f"{self.maximum_expected_programmes}"
            )
        if len({programme.id for programme in programmes}) != len(programmes):
            raise ValueError("UBC official catalogue generated duplicate IDs")

        failures = []

        def parse_one(programme: DiscoveredProgramme) -> DiscoveredProgramme:
            try:
                return _parse_detail(
                    programme,
                    fetcher(programme.source_url),
                    minimum_intake_year=self.minimum_intake_year,
                )
            except Exception as exc:
                failures.append((programme.id, type(exc).__name__, str(exc)[:180]))
                return replace(
                    programme,
                    deadline_text=(
                        "Official UBC programme page could not be checked during "
                        f"discovery: {type(exc).__name__}: {str(exc)[:180]}"
                    ),
                )

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            detailed = list(executor.map(parse_one, programmes))
        if len(failures) > self.maximum_detail_failures:
            sample = "; ".join(": ".join(item) for item in failures[:3])
            raise ValueError(
                f"UBC detail discovery failed for {len(failures)} programmes: {sample}"
            )
        warnings = []
        if failures:
            count = len(failures)
            warnings.append(
                {
                    "reason": "TRANSPORT_ERROR",
                    "message": (
                        "UBC detail discovery could not retrieve "
                        f"{count} official programme {'page' if count == 1 else 'pages'}."
                    ),
                    "sourceUrl": self.catalog_url,
                    "programmeIds": sorted(item[0] for item in failures),
                }
            )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=detailed,
            warnings=warnings,
        )


def _catalogue_programmes(html: str) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    programmes = []
    for row in soup.select("table.views-table tbody tr"):
        cells = [
            _normalise(cell.get_text(" ", strip=True)) for cell in row.select("td")
        ]
        link = row.select_one("td:nth-of-type(2) a[href]")
        if len(cells) < 3 or link is None:
            continue
        specialization, name, faculty = cells[:3]
        source_url = _canonical_url(urljoin(CATALOG_URL, str(link["href"])))
        programme_id = (
            EXISTING_CS_ID
            if name == "Master of Science in Computer Science (MSc)"
            else f"ubc-{_slug(name)}"
        )
        programmes.append(
            DiscoveredProgramme(
                id=programme_id,
                name=name,
                degree_type=_degree_type(name),
                faculty=faculty,
                department=specialization,
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    "Programme found in UBC's official graduate degree directory; "
                    "the programme deadline section is pending inspection."
                ),
                parse_status="no-deadline",
                retrieval_method="official-graduate-directory-and-programme-page-html",
                evidence_quality="official-full-text",
            )
        )
    return programmes


def _parse_detail(
    programme: DiscoveredProgramme,
    html: str,
    *,
    minimum_intake_year: int,
) -> DiscoveredProgramme:
    soup = BeautifulSoup(html, "html.parser")
    blocks = [
        _normalise(block.get_text(" ", strip=True))
        for block in soup.select(".view-gps-sits-ipo")
        if not block.select_one(".view-gps-sits-ipo")
    ]
    if not blocks:
        return replace(
            programme,
            deadline_text=(
                "UBC's official programme page does not expose the central SITS "
                "deadline block. No exact opening and closing date pair is inferred."
            ),
        )
    windows, evidence = _parse_windows(
        blocks,
        source_url=programme.source_url,
        minimum_intake_year=minimum_intake_year,
    )
    if not evidence and any("have not yet been configured" in text for text in blocks):
        evidence = (
            "UBC's official programme page says application open dates and deadlines "
            "for an upcoming intake have not yet been configured."
        )
    elif not evidence:
        evidence = (
            "UBC's official programme page does not publish an exact application "
            f"opening and closing date pair for a {minimum_intake_year} or later intake."
        )
    return replace(
        programme,
        windows=windows,
        deadline_text=evidence,
        parse_status="parsed" if windows else "no-deadline",
    )


def _parse_windows(
    blocks: list[str],
    *,
    source_url: str,
    minimum_intake_year: int,
) -> tuple[list[DiscoveredWindow], str]:
    # UBC uses the same view class for Apply Now, detailed schedules and summaries.
    # Require one complete row. Even a partial second row may contradict its dates.
    observed: dict[str, dict[str, str]] = {}
    complete: dict[str, str] = {}
    conflicts: set[str] = set()
    fields = {
        "open": _OPEN_RE,
        "canadian": _CANADIAN_RE,
        "international": _INTERNATIONAL_RE,
    }
    for text in blocks:
        matches = list(_INTAKE_RE.finditer(text))
        for index, match in enumerate(matches):
            intake = match.group("intake")
            if int(intake.rsplit(" ", 1)[1]) < minimum_intake_year:
                continue
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            row = text[match.start() : end].strip()
            dates = observed.setdefault(intake, {})
            present = set()
            for key, pattern in fields.items():
                for value in pattern.findall(row):
                    date = _iso_date(value)
                    if dates.setdefault(key, date) != date:
                        conflicts.add(intake)
                    present.add(key)
            if len(present) == len(fields):
                complete.setdefault(intake, row)

    windows = []
    evidence = []
    for intake, dates in observed.items():
        if intake in conflicts:
            evidence.append(f"UBC's application dates conflict for {intake}.")
            continue
        if intake not in complete:
            continue
        evidence.append(complete[intake])
        opens_at = dates["open"]
        canadian_close = dates["canadian"]
        international_close = dates["international"]
        if canadian_close == international_close:
            windows.append(
                DiscoveredWindow(
                    round="Application deadline",
                    applicant_categories=["all"],
                    opens_at=opens_at,
                    closes_at=canadian_close,
                    intake=intake,
                    source_url=source_url,
                )
            )
            continue
        windows.extend(
            [
                DiscoveredWindow(
                    round="Canadian applicant deadline",
                    applicant_categories=["domestic-students"],
                    opens_at=opens_at,
                    closes_at=canadian_close,
                    intake=intake,
                    source_url=source_url,
                ),
                DiscoveredWindow(
                    round="International applicant deadline",
                    applicant_categories=["international-students"],
                    opens_at=opens_at,
                    closes_at=international_close,
                    intake=intake,
                    source_url=source_url,
                ),
            ]
        )
    if windows and not conflicts and all(row in blocks[0] for row in evidence):
        return windows, blocks[0]
    return windows, " ".join(evidence)


def _catalogue_page_url(page: int) -> str:
    return f"{CATALOG_URL}?lev=Master%27s&page={page}"


def _degree_type(name: str) -> str:
    match = re.search(r"\(([^()]*)\)$", name)
    return match.group(1) if match else "Master"


def _iso_date(value: str) -> str:
    return datetime.strptime(value, "%d %B %Y").date().isoformat()


def _canonical_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "www.grad.ubc.ca"
        or "/graduate-degree-programs/" not in parsed.path
    ):
        raise ValueError(f"UBC catalogue contained a non-official URL: {value}")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def _normalise(value: object) -> str:
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _slug(value: object) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", _normalise(value))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
