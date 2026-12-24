from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "the-university-of-manchester"
CATALOG_URL = "https://www.manchester.ac.uk/study/masters/courses/list/basic/"
APPLICATION_URL = "https://www.manchester.ac.uk/study/masters/admissions/how-to-apply/"
POSTGRADUATE_URL = "https://www.manchester.ac.uk/study/postgraduate/how-to-apply/"
DIRECT_ROUTES = {
    APPLICATION_URL,
    "https://www.manchester.ac.uk/study/masters/admissions/apply/",
}
AMBS_APPLICATION_URL = (
    "https://www.alliancembs.manchester.ac.uk/study/masters/how-to-apply/"
)
COURSE_PATH_RE = re.compile(
    r"^/study/masters/courses/list/(?P<code>\d{5})/(?P<slug>[^/]+)/?$",
    re.I,
)
DEGREE_RE = re.compile(
    r"\b(?P<degree>MSc|MA|MRes|MPhil|MEng|MEd|LLM|MBA|MPH|MPP|MPA|"
    r"MMus|MusM|MArch|MClin\s+Res|Master(?:'s)?(?:\s+of)?)\b",
    re.I,
)
DATE_TEXT = r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]+\s+20\d{2}\b"
CENTRAL_OPENING_RE = re.compile(
    rf"Applications for our (20\d{{2}})/(\d{{2}}) master['’]s programmes "
    rf"will open on ({DATE_TEXT})\s*\.",
    re.I,
)
STAGE_DEADLINE_RE = re.compile(
    r"\b(?:Stage|Round)\s*(?P<number>[1-9]\d*)\b\s*[:.–—-]?\s*"
    rf"(?:Complete\s+)?Applications?\s+received\s+by\s*(?P<date>{DATE_TEXT})",
    re.I,
)
UNCONFIRMED_RE = re.compile(
    r"\b(?:application (?:deadlines?|closing dates?)|deadlines? for applications)"
    r"(?: for (?:(?:September )?20\d{2} entry|this course))?"
    r"\s*(?:is |are |: *)?(?:yet )?(?:to be confirmed|TBC)\b",
    re.I,
)
APPLICATION_YEAR_RE = re.compile(
    r"\bApplications for (?:September )?(20\d{2}) entry\b", re.I
)
NAMED_DEADLINE_RE = re.compile(
    rf"(?:the\s+)?application\s+(?:closing\s+)?deadline"
    rf"(?:\s+for\s+this\s+course)?\s*(?:is|:)?\s*(?P<date>{DATE_TEXT})",
    re.I,
)
CLOSES_RE = re.compile(
    rf"applications?\s+(?:close|closes|must\s+be\s+submitted)"
    rf"(?:\s+on|\s+by|\s*:)?\s*(?P<date>{DATE_TEXT})",
    re.I,
)
INTAKE_RE = re.compile(
    r"\b(?:year of entry:\s*(?P<label_year>20\d{2})|(?P<title_year>20\d{2})\s+entry\b)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class CentralOpening:
    intake: str
    opens_at: str
    excerpt: str
    routes: frozenset[str]


@dataclass(frozen=True, slots=True)
class SharedDeadlineRule:
    intake: str
    windows: tuple[DiscoveredWindow, ...]
    excerpt: str


class ManchesterAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "missing"
    replace_pending_candidates = True

    def __init__(
        self,
        minimum_expected_programmes: int = 260,
        detail_workers: int = 10,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.detail_workers = detail_workers

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        programmes = _catalogue_programmes(fetcher(CATALOG_URL))
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "University of Manchester catalogue only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )

        try:
            ambs_rule = _parse_ambs_rule(fetcher(AMBS_APPLICATION_URL))
        except Exception:
            ambs_rule = None
        central = _central_opening(fetcher)

        def parse_one(programme: DiscoveredProgramme) -> DiscoveredProgramme:
            try:
                return _parse_detail(
                    programme, fetcher(programme.source_url), ambs_rule, central
                )
            except Exception as exc:
                return replace(
                    programme,
                    deadline_text=(
                        "Official programme page could not be checked during "
                        f"discovery: {type(exc).__name__}: {str(exc)[:180]}"
                    ),
                )

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            detailed = list(executor.map(parse_one, programmes))
        return DiscoveredCatalog(application_opens_at=None, programmes=detailed)


def _catalogue_programmes(html: str) -> list[DiscoveredProgramme]:
    soup = BeautifulSoup(html, "html.parser")
    programmes = {}
    for link in soup.find_all("a", href=True):
        title = _normalise(link.get_text(" ", strip=True))
        if not DEGREE_RE.search(title):
            continue
        source_url = _course_url(link["href"])
        if source_url is None:
            continue
        programme_id = f"manchester-{_slug(title)}"
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=title,
            degree_type=_degree_type(title),
            faculty="",
            department="",
            source_url=source_url,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text=(
                "Programme found in the official University of Manchester "
                "master's catalogue; no exact application deadline was found."
            ),
            parse_status="no-deadline",
            retrieval_method="official-page",
            evidence_quality="official-full-text",
        )
    return sorted(programmes.values(), key=lambda item: item.id)


def _central_opening(fetcher: Callable[[str], str]) -> CentralOpening | None:
    try:
        soup = BeautifulSoup(fetcher(APPLICATION_URL), "html.parser")
    except Exception:
        return None
    matches = list(
        CENTRAL_OPENING_RE.finditer(_normalise(soup.get_text(" ", strip=True)))
    )
    if len(matches) != 1:
        return None
    year, end, opening = matches[0].groups()
    intake = f"September {year}"
    opens_at = _cycle_date(opening, intake)
    if not opens_at or (int(year) + 1) % 100 != int(end):
        return None
    routes = DIRECT_ROUTES.copy()
    # Some departments still point at the postgraduate chooser. Verify its
    # taught master's destination before using the university schedule.
    try:
        chooser = BeautifulSoup(fetcher(POSTGRADUATE_URL), "html.parser")
    except Exception:
        chooser = None
    if chooser and any(
        urljoin(POSTGRADUATE_URL, link["href"]) == APPLICATION_URL
        and _normalise(link.get_text(" ", strip=True)).lower().endswith("apply now")
        for link in chooser.select("a[href]")
    ):
        routes.update(
            {POSTGRADUATE_URL, "http://www.manchester.ac.uk/postgraduate/howtoapply/"}
        )
    return CentralOpening(intake, opens_at, matches[0].group(), frozenset(routes))


def _matches_central_route(
    opening: CentralOpening,
    windows: list[DiscoveredWindow],
    soup: BeautifulSoup,
    page_text: str,
    application_text: str,
) -> bool:
    # Stages are cutoffs in a single application cycle. Never assign a
    # university default to an individual, partial or restricted schedule.
    if (
        not windows
        or windows[0].intake != opening.intake
        or f"beginning {opening.intake}" not in page_text
        or opening.opens_at >= windows[0].closes_at
        or re.search(
            r"\bopen(?:s|ing|ed)?\b|\b(?:only for|applicants only(?! submit)|"
            r"applications? (?:are )?closed|(?:international|home|overseas|UK|domestic) "
            r"(?:students|applicants) (?:must|should|need|may only))\b",
            application_text,
            re.I,
        )
    ):
        return False
    stages = re.findall(r"\b(?:Stage|Round)\s*(\d+)\b", application_text, re.I)
    if stages != [str(i) for i in range(1, len(windows) + 1)] or any(
        window.round != f"Stage {index}" for index, window in enumerate(windows, 1)
    ):
        return False
    links = {
        urljoin(CATALOG_URL, link["href"])
        for link in soup.select("a[href]")
        if _normalise(link.get_text(" ", strip=True)).lower().startswith("apply online")
    }
    return len(links) == 1 and links <= opening.routes


def _parse_detail(
    programme: DiscoveredProgramme,
    html: str,
    ambs_rule: SharedDeadlineRule | None,
    central: CentralOpening | None = None,
) -> DiscoveredProgramme:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1")
    heading_text = _normalise(heading.get_text(" ", strip=True)) if heading else ""
    title = heading_text if DEGREE_RE.search(heading_text) else programme.name
    page_text = _normalise(soup.get_text(" ", strip=True))
    intake_match = INTAKE_RE.search(page_text)
    intake = None
    if intake_match:
        year = intake_match.group("label_year") or intake_match.group("title_year")
        intake = f"September {year}"
    application_text, links_to_ambs_deadlines = _application_section(
        soup, programme.source_url
    )
    windows, excerpt = _application_windows(
        application_text, intake, programme.source_url
    )
    department = _definition_value(soup, "Department")
    faculty = _definition_value(soup, "School/Faculty") or department
    degree_type = _degree_type(title)
    parse_status = "incomplete" if windows else "no-deadline"
    if (
        central
        and faculty != "Alliance Manchester Business School"
        and degree_type in {"MA", "MSc", "LLM", "MEd"}
        and _matches_central_route(central, windows, soup, page_text, application_text)
    ):
        windows = [
            replace(w, opens_at=central.opens_at, opens_at_basis="official")
            for w in windows
        ]
        excerpt = f"{central.excerpt} ({APPLICATION_URL}) {excerpt}"
        parse_status = "parsed"
    if (
        ambs_rule is not None
        and not windows
        and not excerpt
        and intake == ambs_rule.intake
        and faculty == "Alliance Manchester Business School"
        and degree_type in {"MSc", "MA"}
        and links_to_ambs_deadlines
    ):
        windows = list(ambs_rule.windows)
        excerpt = ambs_rule.excerpt
        parse_status = "parsed"
    return replace(
        programme,
        id=f"manchester-{_slug(title)}",
        name=title,
        degree_type=degree_type,
        faculty=faculty,
        department=department,
        windows=windows,
        deadline_text=(
            excerpt
            if excerpt
            else (
                "The official course page does not publish an exact application "
                "closing date. Manchester states that many master's courses do "
                "not have official closing dates."
            )
        ),
        parse_status=parse_status,
    )


def _parse_ambs_rule(html: str) -> SharedDeadlineRule | None:
    soup = BeautifulSoup(html, "html.parser")
    text = _normalise(soup.get_text(" ", strip=True))
    opening = re.search(
        rf"Applications for September\s+(?P<intake>20\d{{2}})\s+entry\s+"
        rf"will open\s+(?:on\s+)?(?P<opens>{DATE_TEXT})",
        text,
        re.I,
    )
    if opening is None or UNCONFIRMED_RE.search(text):
        return None
    tables = [
        table
        for table in soup.select("table")
        if [
            _normalise(cell.get_text(" ", strip=True)).lower().rstrip(":")
            for cell in table.select("th")[:2]
        ]
        == ["stage", "application received by"]
    ]
    if len(tables) != 1:
        return None
    intake = f"September {opening.group('intake')}"
    opens_at = _cycle_date(opening.group("opens"), intake)
    if not opens_at:
        return None
    windows = []
    evidence = [opening.group(0) + "."]
    previous_deadline = opens_at
    for row in tables[0].select("tr"):
        cells = [
            _normalise(cell.get_text(" ", strip=True)) for cell in row.select("td")
        ]
        if len(cells) < 2 or not cells[0].isdigit():
            continue
        closes_at = _cycle_date(cells[1], intake)
        if not closes_at:
            return None
        if int(cells[0]) != len(windows) + 1 or closes_at <= previous_deadline:
            return None
        previous_deadline = closes_at
        evidence.append(f"Stage {cells[0]}: application received by {cells[1]}.")
        # Each stage is a cutoff for the same intake application, not a reopening.
        windows.append(
            DiscoveredWindow(
                round=f"Stage {cells[0]}",
                opens_at=opens_at,
                closes_at=closes_at,
                intake=intake,
                source_url=AMBS_APPLICATION_URL,
                opens_at_basis="official",
            )
        )
    if not windows:
        return None
    return SharedDeadlineRule(
        intake=intake,
        windows=tuple(windows),
        excerpt=" ".join(evidence),
    )


def _application_section(soup: BeautifulSoup, source_url: str) -> tuple[str, bool]:
    heading = next(
        (
            item
            for item in soup.find_all(["h2", "h3"])
            if _normalise(item.get_text(" ", strip=True)).lower()
            == "application and selection"
        ),
        None,
    )
    if heading is None:
        return "", False
    parts = []
    links_to_ambs_deadlines = False
    for item in heading.find_all_next(["h2", "h3", "p", "li", "a"]):
        if item.name == "h2" and item is not heading:
            break
        text = _normalise(item.get_text(" ", strip=True))
        if item.name == "a":
            link = urljoin(source_url, str(item.get("href", "")))
            if (
                link.rstrip("/") == AMBS_APPLICATION_URL.rstrip("/")
                and "deadline" in text.lower()
            ):
                links_to_ambs_deadlines = True
            continue
        if text:
            parts.append(text)
    return " ".join(parts), links_to_ambs_deadlines


def _application_windows(
    text: str,
    intake: str | None,
    source_url: str,
) -> tuple[list[DiscoveredWindow], str]:
    # Return a reason as well as an empty list on conflicts. A shared school
    # calendar must not override ambiguous programme-specific instructions.
    if not intake:
        return [], "No confirmed year of entry on the programme page."
    if notice := UNCONFIRMED_RE.search(text):
        return [], notice.group(0) + "."
    for entry in APPLICATION_YEAR_RE.finditer(text):
        if not intake.endswith(entry.group(1)):
            return [], entry.group(0) + ": conflicts with the course year."

    matches = list(STAGE_DEADLINE_RE.finditer(text))
    if not matches:
        matches = [
            match
            for pattern in (NAMED_DEADLINE_RE, CLOSES_RE)
            for match in pattern.finditer(text)
        ]
    windows = []
    evidence = []
    deadlines = {}
    for match in matches:
        closes_at = _cycle_date(match.group("date"), intake)
        if not closes_at:
            continue
        stage = match.groupdict().get("number")
        label = f"Stage {stage}" if stage else "Application deadline"
        if label in deadlines and deadlines[label] != closes_at:
            return [], f"Conflicting course deadlines for {label}."
        if windows and closes_at <= windows[-1].closes_at:
            continue
        deadlines[label] = closes_at
        evidence.append(match.group(0))
        windows.append(
            DiscoveredWindow(
                round=label,
                opens_at=None,
                closes_at=closes_at,
                intake=intake,
                source_url=source_url,
            )
        )
    if matches and not windows:
        return [], "No valid application deadlines for the stated entry cycle."
    return windows, ". ".join(evidence)


def _cycle_date(value: str, intake: str) -> str | None:
    # September entry pages sometimes retain a previous year's schedule.
    # Keep only dates from the preceding September through the intake month.
    year = int(intake[-4:])
    try:
        parsed = _date(value)
    except ValueError:
        return None
    if f"{year - 1}-09" <= parsed[:7] <= f"{year}-09":
        return parsed
    return None


def _definition_value(soup: BeautifulSoup, label: str) -> str:
    term = next(
        (
            item
            for item in soup.find_all("dt")
            if _normalise(item.get_text(" ", strip=True)).lower() == label.lower()
        ),
        None,
    )
    if term is None:
        return ""
    value = term.find_next_sibling("dd")
    return _normalise(value.get_text(" ", strip=True)) if value else ""


def _course_url(href: str) -> str | None:
    absolute = urljoin(CATALOG_URL, href)
    parts = urlsplit(absolute)
    if COURSE_PATH_RE.match(parts.path) is None:
        return None
    return urlunsplit(("https", "www.manchester.ac.uk", parts.path, "", ""))


def _degree_type(title: str) -> str:
    match = DEGREE_RE.search(title)
    if match is None:
        return "Master"
    degree = _normalise(match.group("degree"))
    return "Master" if degree.lower().startswith("master") else degree


def _date(value: str) -> str:
    cleaned = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", value, flags=re.I)
    for date_format in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(cleaned, date_format).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unsupported Manchester application date: {value}")


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")


def _normalise(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())
