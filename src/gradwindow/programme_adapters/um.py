from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)

UNIVERSITY_ID = "universiti-malaya-um"
CATALOG_URL = "https://study.um.edu.my/pg-faculties"
DEADLINES_URL = "https://study.um.edu.my/how-to-apply"
APPLICATION_URL = "https://apply.um.edu.my"
STUDY_URL = "https://study.um.edu.my/"
_AUDIENCES = {
    "POSTGRADUATE - FOR MALAYSIAN AND INTERNATIONAL": "all",
    "POSTGRADUATE - FOR INTERNATIONAL": "international-students",
    "POSTGRADUATE - FOR MALAYSIAN": "domestic-students",
}
_HEADERS = [
    "CHANNELS",
    "INTAKE",
    "OPEN APPLICATION",
    "APPLICATION DEADLINE",
    "PROGRAMMES SEARCH",
]
_SCOPE = re.compile(
    r"Mode of Delivery: Conventional Faculty: (?P<faculty>[^-]+) - "
    r"(?P<courses>.+) Mode of Study: Full-Time Level of Study: (?:\* )?Master "
    r"Mode of Programme: (?P<modes>(?:\*+\s*(?:Clinical|Coursework|Research|Mixed Mode)\s*)+)"
)


class UMAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (DEADLINES_URL,)

    def __init__(self, minimum_expected_programmes: int = 125) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        root = BeautifulSoup(fetcher(CATALOG_URL), "html.parser")
        faculty_pages: dict[str, str] = {}
        for link in root.select('a[href*="pg-"]'):
            href = str(link.get("href", ""))
            url = urljoin(CATALOG_URL, href)
            if url.startswith(STUDY_URL + "pg-") and url.rstrip("/") != CATALOG_URL:
                faculty_pages[url] = _text(link).title()
        policies = _policies(fetcher(DEADLINES_URL))
        programmes: dict[str, DiscoveredProgramme] = {}
        for url, faculty in faculty_pages.items():
            soup = BeautifulSoup(fetcher(url), "html.parser")
            for card in soup.select(".course-card"):
                link = card.select_one("a[href]")
                if link is None:
                    continue
                name = _text(link)
                if not re.match(r"^(Master|MBA|MSc)\b", name, re.I):
                    continue
                source_url = urljoin(url, str(link.get("href", "")))
                if not source_url.startswith(STUDY_URL) or source_url == url:
                    continue
                programme_id = f"um-{_slug(name)}"
                if name == "Master of Computer Science (Applied Computing)":
                    programme_id = "um-computer-science-applied-computing-master"
                # The existing Master of Arts ID belongs to Creative Arts.
                if name == "Master of Arts" and faculty == "Arts And Social Sciences":
                    programme_id = "um-master-of-arts-arts-and-social-sciences"
                if (
                    programme_id in programmes
                    and programmes[programme_id].source_url != source_url
                ):
                    raise ValueError(f"Ambiguous UM programme ID: {programme_id}")
                windows, note = _course_windows(
                    card, policies.get((faculty.casefold(), _key(name)), []), faculty
                )
                programmes[programme_id] = DiscoveredProgramme(
                    id=programme_id,
                    name=name,
                    degree_type=_degree_type(name),
                    faculty=faculty,
                    department=faculty,
                    source_url=source_url,
                    application_url=APPLICATION_URL,
                    windows=windows,
                    deadline_text=note,
                    parse_status="parsed" if windows else "no-deadline",
                    retrieval_method="official-faculty-directory",
                    evidence_quality="official-full-text",
                )
        result = sorted(programmes.values(), key=lambda item: item.name)
        if len(result) < self.minimum_expected_programmes:
            raise ValueError(
                f"Universiti Malaya catalogue contained {len(result)} master's programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=result)


def _text(node) -> str:
    return " ".join(node.get_text(" ", strip=True).split())


def _key(name: str) -> str:
    return re.sub(r"\s*-\s*", "-", name.replace("&", "and")).casefold()


def _intake(label: str) -> str | None:
    match = re.fullmatch(
        r"(Semester I \(October\)|Semester II \(March\)|Term I \(June\)) "
        r"Intake,? Academic Session (20\d\d)(?:/(20\d\d))?",
        label,
    )
    if not match:
        return None
    term, first, second = match.groups()
    if term == "Term I (June)":
        return f"June {first}" if second is None else None
    if not second or int(second) != int(first) + 1:
        return None
    return f"October {first}" if term == "Semester I (October)" else f"March {second}"


def _date(cell: str) -> str | None:
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return (
                datetime.strptime(cell.replace(" Sept ", " Sep "), fmt)
                .date()
                .isoformat()
            )
        except ValueError:
            continue
    return None


def _policies(html: str) -> dict[tuple[str, str], list[DiscoveredWindow]]:
    # The March rows cover only programmes in the intake-specific selection.
    # Neither a catalogue mode nor a link slug establishes eligibility.
    policies = defaultdict(list)
    found_calendar = False
    for table in BeautifulSoup(html, "html.parser").select("table"):
        in_calendar = False
        for row in table.select("tr"):
            cells = [_text(c) for c in row.find_all(["th", "td"], recursive=False)]
            if cells == _HEADERS:
                in_calendar = True
                continue
            if not in_calendar or not cells or not cells[0].startswith("POSTGRADUATE"):
                continue
            found_calendar = True
            if len(cells) != 5 or cells[0] not in _AUDIENCES:
                continue
            channel, session, opening, deadline, details = cells
            # UM's inline formatting splits words across spans.
            session = session.replace("S emester", "Semester").replace(
                "Inta ke", "Intake"
            )
            scope = _SCOPE.fullmatch(details)
            intake = _intake(session)
            if not scope or not intake:
                continue
            start, end = _date(opening), _date(deadline)
            year = int(intake[-4:])
            if (
                not start
                or not end
                or not f"{year - 1}-01-01" <= start <= end <= f"{year}-12-31"
            ):
                continue
            if end[:7] > datetime.strptime(intake, "%B %Y").strftime("%Y-%m"):
                continue
            markers = re.findall(
                r"(\*+)\s*(Clinical|Coursework|Research|Mixed Mode)", scope["modes"]
            )
            modes = dict(markers)
            if len(markers) != len(modes):
                continue
            faculty = scope["faculty"]
            # Preserve hyphenated course names and any trailing restrictions.
            for entry in re.split(r" - (?=Master )", scope["courses"]):
                name = entry.rstrip("*").strip()
                marker = entry[len(name) :].strip()
                mode = modes.get(marker) if marker or len(modes) > 1 else modes.get("*")
                if not mode or not name.startswith("Master "):
                    continue
                policies[faculty.casefold(), _key(name)].append(
                    DiscoveredWindow(
                        round=mode,
                        intake=intake,
                        applicant_categories=[_AUDIENCES[channel]],
                        opens_at=start,
                        closes_at=end,
                        opens_at_basis="official",
                        source_url=DEADLINES_URL,
                        opening_evidence=f"{channel} | {session} | Open application: {opening}",
                        closing_evidence=(
                            f"Application deadline: {deadline} | Mode of Delivery: Conventional | "
                            f"Faculty: {faculty} | {entry} | Mode of Study: Full-Time | "
                            f"Mode of Programme: {marker}{mode}"
                        ),
                    )
                )
    if not found_calendar:
        raise ValueError(
            "Universiti Malaya postgraduate application calendar not found"
        )
    return policies


def _course_windows(
    card, rows: list[DiscoveredWindow], faculty: str
) -> tuple[list[DiscoveredWindow], str]:
    selected = []
    note = "No unambiguous programme-specific intake and applicant dates."
    for w in rows:
        mode = w.round.lower().replace(" ", "-")
        if (
            card.get("data-category") != mode
            or mode not in card.get("class", [])
            or card.get("data-mode") != "fulltime"
        ):
            continue
        # Clinical medicine also requires a separate entrance assessment.
        # Some course descriptions list only October/March, not the June term.
        if faculty == "Medicine" and mode == "clinical":
            note = f"Check clinical entrance assessment and intake. {w.opening_evidence} {w.closing_evidence}"
            continue
        if w not in selected:
            selected.append(w)
    audiences = defaultdict(set)
    for w in selected:
        seen = audiences[w.intake]
        category = w.applicant_categories[0]
        if seen and ("all" in seen or category == "all" or category in seen):
            return (
                [],
                "Different application calendars for the same intake require review.",
            )
        seen.add(category)
    if selected:
        note = " ".join(f"{w.opening_evidence} {w.closing_evidence}" for w in selected)
    return selected, note


def _degree_type(name: str) -> str:
    if name.startswith(("MBA", "MSc")):
        return name.split()[0]
    match = re.match(r"Master of ([A-Za-z]+)", name)
    return (
        f"M{match.group(1)[0]}"
        if match and match.group(1) in {"Arts", "Science"}
        else "Master"
    )


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
