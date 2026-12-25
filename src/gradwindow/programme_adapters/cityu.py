from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    InconsistentCatalogueError,
)

UNIVERSITY_ID = "city-university-of-hong-kong"
CATALOG_URL = "https://www.cb.cityu.edu.hk/en/pg/taught-postgraduate-programmes/list"
APPLICATION_URL = (
    "https://www.cb.cityu.edu.hk/en/pg/taught-postgraduate-programmes/apply-now"
)


class CityUAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "official"
    replace_pending_candidates = True

    def __init__(self, minimum_expected_programmes: int = 65) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        intake, earliest_opening = _catalogue_cycle(soup)
        programmes: dict[str, DiscoveredProgramme] = {}
        for row in soup.select("tr"):
            link = row.select_one('a[href*="/programme/"]')
            code_node = row.find("td")
            if link is None or code_node is None:
                continue
            name = next(iter(link.stripped_strings), "").strip()
            if not name or name.lower().startswith("postgraduate certificate"):
                continue
            code = code_node.get_text(strip=True).upper()
            if not code:  # The "New Programme Highlights" banner is also a table.
                continue
            source_url = urljoin(CATALOG_URL, str(link["href"]))
            _check_programme_url(source_url, intake, code)
            windows = _windows(
                row.select_one("[app_start_date]"), code, name, intake, earliest_opening
            )
            # A joint programme can be listed under more than one department.
            previous = programmes.get(code)
            if previous:
                if (
                    previous.source_url != source_url
                    or previous.name != name
                    or previous.windows != windows
                ):
                    raise InconsistentCatalogueError(
                        f"Conflicting CityUHK listings for {code}", [CATALOG_URL]
                    )
                continue
            department = _department(row)
            programme_id = f"cityu-{_slug(code)}-{_slug(name)}"
            if name.lower() == "msc computer science":
                programme_id = "cityu-computer-science-msc"
            programmes[code] = DiscoveredProgramme(
                id=programme_id,
                name=name,
                degree_type=_degree_type(name),
                faculty=department,
                department=department,
                source_url=source_url,
                application_url=APPLICATION_URL,
                windows=windows,
                deadline_text=f"CityUHK Programme List {intake}, {code} {name}.",
                parse_status="parsed" if windows else "no-deadline",
                retrieval_method="official-programme-table",
                evidence_quality="official-full-text",
            )
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                f"CityUHK catalogue contained {len(programmes)} master's programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=sorted(programmes.values(), key=lambda item: item.name),
        )


def _catalogue_cycle(soup: BeautifulSoup) -> tuple[str, datetime | None]:
    headings = {tag.get_text(" ", strip=True) for tag in soup.select("h1")}
    match = re.fullmatch(
        r"Programme List (20\d{2})/(\d{2})",
        headings.pop() if len(headings) == 1 else "",
        re.I,
    )
    if not match or (int(match[1]) + 1) % 100 != int(match[2]):
        raise InconsistentCatalogueError(
            "Missing or invalid CityUHK programme list year", [CATALOG_URL]
        )
    intake = f"{match[1]}/{match[2]}"
    # The university-wide admission start is a lower bound only. Individual
    # programmes (e.g. Master of Digital Health) may begin taking applications later.
    earliest = None
    for notice in soup.select("p"):
        for admission in re.finditer(
            r"Admissions to Master['’]s Programmes in (\d{4}/\d+)(?: begin on (\d+ \w+ \d{4}))?",
            notice.get_text(" ", strip=True),
            re.I,
        ):
            if admission[1] != intake:
                raise InconsistentCatalogueError(
                    "Conflicting CityUHK admissions year", [CATALOG_URL]
                )
            if not admission[2]:
                continue
            start = datetime.strptime(admission[2], "%d %B %Y")
            if start.year not in (int(match[1]) - 1, int(match[1])) or (
                earliest and start != earliest
            ):
                raise InconsistentCatalogueError(
                    "Conflicting CityUHK admissions notice", [CATALOG_URL]
                )
            earliest = start
    return intake, earliest


def _check_programme_url(url: str, intake: str, code: str) -> None:
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc not in {"www.cityu.edu.hk", "www.cb.cityu.edu.hk"}
        or not re.fullmatch(r"P\d+[A-Z]?", code)
        or not re.fullmatch(
            rf"(?:/en)?/pg/programme/program-list/{intake[:4]}/(?:[^/]+/)+{code}/?",
            parts.path,
            re.I,
        )
    ):
        raise InconsistentCatalogueError(
            f"Unverified CityUHK {intake} programme link for {code}", [CATALOG_URL]
        )


def _windows(
    dates: Tag | None, code: str, name: str, intake: str, earliest: datetime | None
) -> list[DiscoveredWindow]:
    if dates is None:
        return []
    start = _timestamp(dates.get("app_start_date"))
    year = int(intake[:4])
    if (
        start is None
        or start.year not in (year - 1, year)
        or (earliest and start < earliest)
    ):
        return []
    windows = []
    for label, attribute in (
        ("Local", "app_deadline"),
        ("Non-Local", "app_deadline_nl"),
    ):
        end = _timestamp(dates.get(attribute))
        if end is None or end < start or end.year > year:
            continue
        # The table stores Hong Kong local times. Keep each row's actual time
        # even when it differs from the generic 23:59 shown in the table heading.
        raw_deadline = str(dates[attribute])
        windows.append(
            DiscoveredWindow(
                round="Main round",
                opens_at=start.date().isoformat(),
                closes_at=end.date().isoformat(),
                intake=intake,
                applicant_categories=[f"cityu-{label.lower()}"],
                source_url=CATALOG_URL,
                opens_at_basis="official",
                opening_evidence=(
                    f"CityUHK Programme List {intake}, {code} {name}. "
                    f"Applications open {dates['app_start_date']} HKT (app_start_date)."
                ),
                closing_evidence=(
                    f"{label} application deadline {raw_deadline} HKT ({attribute})."
                ),
                deadline_evidence=DeadlineObservation(
                    basis="exact",
                    excerpt=f'Programme List {intake} | {code} | {name} | {label} | {attribute}="{raw_deadline}"',
                    date_text=raw_deadline,
                    source_url=CATALOG_URL,
                ),
            )
        )
    return windows


def _department(row: Tag) -> str:
    caption = row.find_previous("caption")
    return " ".join(caption.stripped_strings) if caption else "CityUHK"


def _timestamp(value: object) -> datetime | None:
    try:
        return datetime.strptime(str(value), "%Y/%m/%d %H:%M:%S")
    except ValueError:
        return None


def _degree_type(name: str) -> str:
    match = re.match(r"(MSc|MA|MSocSc|LLM|MFA|MArch|MBA|EMBA)\b", name, re.I)
    return match.group(1) if match else "Master"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
