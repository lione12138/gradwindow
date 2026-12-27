from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

CATALOG_URL = "https://www.imperial.ac.uk/study/courses/?courseType=Postgraduate+taught"
APPLICATION_URL = "https://myimperial.powerappsportals.com/"
UNIVERSITY_ID = "imperial-college-london"

ROUND_HEADING_RE = re.compile(r"Round (?P<round>[1-9]\d*)", flags=re.IGNORECASE)
DAY = r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) \d{1,2} [A-Za-z]+ 20\d{2}"
OPEN_CLOSE_RE = re.compile(
    rf"Applications open on (?P<opens>{DAY}) Applications close on (?P<closes>{DAY})"
    rf"(?: Decision by {DAY})?",
    flags=re.IGNORECASE,
)
SUMMARY_RE = re.compile(rf"Application deadlines [–-] (Round \d+) closes on ({DAY})\.?")


class ImperialAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL

    def __init__(
        self,
        minimum_expected_programmes: int = 150,
        detail_workers: int = 8,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.detail_workers = detail_workers

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        first_page = fetcher(self.catalog_url)
        catalog = self.parse_catalog(first_page)
        pages = _pagination_pages(first_page)
        seen_urls = {programme.source_url for programme in catalog.programmes}
        programmes = list(catalog.programmes)
        for page_number in pages:
            page_url = f"{self.catalog_url}&page={page_number}"
            page_catalog = self.parse_catalog(fetcher(page_url), validate=False)
            for programme in page_catalog.programmes:
                if programme.source_url not in seen_urls:
                    programmes.append(programme)
                    seen_urls.add(programme.source_url)

        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "Imperial catalog only contained "
                f"{len(programmes)} postgraduate-taught programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            programmes = list(
                executor.map(
                    lambda programme: self._parse_detail(
                        programme,
                        fetcher(programme.source_url),
                    ),
                    programmes,
                )
            )
        programmes = sorted(
            {programme.id: programme for programme in programmes}.values(),
            key=lambda item: item.id,
        )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)

    def parse_catalog(
        self,
        html: str,
        *,
        validate: bool = True,
    ) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        programmes = [
            programme
            for card in soup.select(".course-card")
            if (programme := self._parse_card(card)) is not None
        ]
        programmes = sorted(
            {programme.id: programme for programme in programmes}.values(),
            key=lambda item: item.id,
        )
        if validate and not programmes:
            raise ValueError("Imperial postgraduate-taught course cards were not found")
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)

    def _parse_card(self, card) -> DiscoveredProgramme | None:
        title_link = card.select_one(".course-card__title a[href]")
        if title_link is None:
            return None
        title = _normalise_text(title_link.get_text(" ", strip=True))
        degree_node = card.select_one(".course-tags-list__qualification")
        degree_type = (
            _normalise_text(degree_node.get_text(" ", strip=True))
            if degree_node is not None
            else ""
        )
        if not title or not degree_type:
            return None
        source_url = _canonical_url(urljoin(self.catalog_url, title_link["href"]))
        # The historical catalogue URL now redirects to a mixed directory.
        # Integrated MEng and MSci cards are explicitly undergraduate.
        levels = {
            _normalise_text(node.get_text(" ", strip=True)).casefold()
            for node in card.select(".course-tags-list__type")
        }
        if (levels and levels != {"postgraduate taught"}) or "/undergraduate/" in (
            urlparse(source_url).path
        ):
            return None
        name = f"{degree_type} {title}"
        if degree_type == "MSc" and source_url.startswith(
            "https://www.imperial.ac.uk/business-school/study/masters/"
        ):
            # The Business School moved its courses to a separate directory.
            # Keep its current display titles and the established programme IDs.
            name = title if title.startswith("MSc ") else name
            title = name.removeprefix("MSc ").replace("&", "and")
            if source_url.endswith("/management/") and name in {
                "MSc in Management",
                "MSc in Management (MiM)",
            }:
                title = "MSc in Management"
            elif (
                source_url.endswith("/strategic-marketing-online/")
                and name == "MSc Strategic Marketing (online, part-time)"
            ):
                title = "Strategic Marketing (Online)"
        elif (
            degree_type == "MBA"
            and source_url.startswith(
                "https://www.imperial.ac.uk/business-school/study/mba/"
            )
            and title.endswith(" MBA")
        ):
            name = title
        return DiscoveredProgramme(
            id=_programme_id(title, degree_type),
            name=name,
            degree_type=degree_type,
            faculty="",
            department="",
            source_url=source_url,
            application_url=self.application_url,
            windows=[],
            deadline_text=(
                "Imperial's postgraduate-taught course directory identifies this "
                "course; exact application rounds are parsed from the course page "
                "when published."
            ),
            parse_status="no-deadline",
        )

    def _parse_detail(
        self,
        programme: DiscoveredProgramme,
        html: str,
    ) -> DiscoveredProgramme:
        soup = BeautifulSoup(html, "html.parser")
        facts = _course_facts(soup)
        department = facts.get("Delivered by", "")
        application_url = _apply_url(soup) or programme.application_url
        rounds_text, windows = _application_rounds(soup, facts.get("Start date", ""))
        if not windows:
            return replace(
                programme,
                faculty="",
                department=department,
                application_url=application_url,
                windows=[],
                parse_status="incomplete" if rounds_text else "no-deadline",
                deadline_text=rounds_text
                or _how_to_apply_excerpt(soup)
                or programme.deadline_text,
            )
        return replace(
            programme,
            faculty="",
            department=department,
            application_url=application_url,
            windows=windows,
            deadline_text=rounds_text,
            parse_status="parsed",
        )


def _pagination_pages(html: str) -> list[int]:
    soup = BeautifulSoup(html, "html.parser")
    pages = set()
    for link in soup.select("nav.pagination a[href]"):
        match = re.search(r"[?&]page=(\d+)", link["href"])
        if match:
            pages.add(int(match.group(1)))
    if not pages:
        return []
    return list(range(2, max(pages) + 1))


def _course_facts(soup: BeautifulSoup) -> dict[str, str]:
    facts: dict[str, str] = {}
    # A shared page may list multiple awards. Do not copy the intake of
    # the last award onto a different one or fill in a missing start date.
    starts = set()
    for block in soup.select(".course-key-facts__items"):
        dates = []
        for item in block.find_all("li", recursive=False):
            heading = item.find("h3")
            if heading is None:
                continue
            key = _normalise_text(heading.get_text(" ", strip=True))
            values = [
                _normalise_text(node.get_text(" ", strip=True))
                for node in item.find_all("h4")
            ]
            if key == "Start date":
                dates.extend(values)
            elif key and values:
                facts[key] = " | ".join(filter(None, values))
        starts.add(dates[0] if len(dates) == 1 else "")
    if len(starts) == 1 and "" not in starts:
        facts["Start date"] = starts.pop()
    return facts


def _round_calendar(panel, entry: datetime, notes: list[str]) -> list[DiscoveredWindow]:
    windows = []
    previous = None
    conditions = list(notes)
    for node in panel.find_all("p"):
        line = _normalise_text(node.get_text(" ", strip=True))
        if line.startswith(
            (
                "Apply by ",
                "We recommend applying ",
                "Students who require a student visa ",
            )
        ):
            conditions.append(line)
    for heading in panel.find_all("h4"):
        label = _normalise_text(heading.get_text(" ", strip=True))
        match = ROUND_HEADING_RE.fullmatch(label)
        # Searching ahead for a list could pair this heading with the next round.
        sibling = heading.find_next_sibling()
        if not match or sibling is None or sibling.name not in {"p", "ul", "div"}:
            return []
        number = int(match["round"])
        if previous is not None and number != previous + 1:
            return []
        previous = number
        details = _normalise_text(sibling.get_text(" ", strip=True))
        if number == 1 and details == "Business School courses only.":
            continue
        dates = OPEN_CLOSE_RE.fullmatch(details)
        if not dates:
            return []
        start = _parse_imperial_date(dates["opens"])
        end = _parse_imperial_date(dates["closes"])
        if (
            not start
            or not end
            or start.year < entry.year - 1
            or not start <= end < entry
            or (number > 1 and end.year != entry.year)
            or (windows and start.date().isoformat() <= windows[-1].closes_at)
        ):
            return []
        windows.append(
            DiscoveredWindow(
                round=f"Round {number}",
                opens_at=start.date().isoformat(),
                closes_at=end.date().isoformat(),
                intake=entry.strftime("%B %Y"),
                opens_at_basis="official",
                opening_evidence=f"Start date {entry:%B %Y} {label} Applications open on {dates['opens']}",
                closing_evidence=" ".join(
                    [f"Applications close on {dates['closes']}", *conditions]
                ),
            )
        )
    return windows


def _application_rounds(
    soup: BeautifulSoup,
    intake: str,
) -> tuple[str, list[DiscoveredWindow]]:
    headings = [
        n
        for n in soup.find_all(["h2", "h3"])
        if _normalise_text(n.get_text(" ", strip=True)).lower() == "application rounds"
    ]
    if not headings:
        return "", []
    panels = []
    for heading in headings:
        panel = heading.find_next_sibling()
        trigger = heading.select_one("[aria-controls]")
        if (
            panel is None
            or panel.name != "div"
            or (trigger and trigger["aria-controls"] != panel.get("id"))
        ):
            return "", []
        panels.append(panel)
    excerpt = _normalise_text(panels[0].get_text(" ", strip=True))[:1600]
    try:
        entry = datetime.strptime(intake, "%B %Y")
    except ValueError:
        return excerpt, []
    paragraphs = [
        _normalise_text(p.get_text(" ", strip=True)) for p in soup.find_all("p")
    ]
    notes = list(
        dict.fromkeys(
            text
            for text in paragraphs
            if text.startswith(
                (
                    "You can submit one application form per year of entry.",
                    "Unless you are from an exempt nationality, you will need an ATAS certificate",
                )
            )
        )
    )
    calendars = [_round_calendar(panel, entry, notes) for panel in panels]
    windows = calendars[0]
    if any(calendar != windows for calendar in calendars[1:]):
        return excerpt, []
    by_round = {w.round: w for w in windows}
    for text in paragraphs:
        if summary := SUMMARY_RE.fullmatch(text):
            deadline = _parse_imperial_date(summary[2])
            window = by_round.get(summary[1])
            if (
                not window
                or not deadline
                or window.closes_at != deadline.date().isoformat()
            ):
                return excerpt, []
    return excerpt, windows


def _how_to_apply_excerpt(soup: BeautifulSoup) -> str:
    heading = next(
        (
            node
            for node in soup.find_all(["h2", "h3"])
            if "how to apply" in _normalise_text(node.get_text(" ", strip=True)).lower()
        ),
        None,
    )
    if heading is None:
        return ""
    parts = []
    current = heading
    while current := current.find_next_sibling():
        if current.name in {"h2", "h3"}:
            break
        text = _normalise_text(current.get_text(" ", strip=True))
        if text:
            parts.append(text)
    return _normalise_text(" ".join(parts)[:1200])


def _apply_url(soup: BeautifulSoup) -> str | None:
    for link in soup.find_all("a", href=True):
        if _normalise_text(link.get_text(" ", strip=True)).lower() == "apply now":
            return urljoin(CATALOG_URL, link["href"])
    return None


def _parse_imperial_date(value: str) -> datetime | None:
    try:
        parsed = datetime.strptime(value, "%A %d %B %Y")
    except ValueError:
        return None
    # strptime accepts a valid weekday name even if the numeric date disagrees.
    if parsed.strftime("%A").casefold() != value.split()[0].casefold():
        return None
    return parsed


def _programme_id(title: str, degree_type: str) -> str:
    return f"imperial-{_slug(title)}-{_slug(degree_type)}"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _canonical_url(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _normalise_text(value: str) -> str:
    return " ".join(str(value).replace("\u00a0", " ").split())
