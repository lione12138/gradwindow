"""Parse an NTU period only in the context of its entry and admission round."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from .base import DiscoveredWindow

ADMISSIONS_URL = (
    "https://admissions.ntu.edu.tw/apply/degree-students/international-students/"
)
CATALOG_URL = (
    "https://oiasystem.ntu.edu.tw/globaladmission/foreign/requirement/dept.list/"
    "id/hXwLg3Je9mtt/fsemester/1/fdisplay/1?lang=en"
)
APPLICATION_URL = "https://oiasystem.ntu.edu.tw/globaladmission/foreign"
ROUND_NUMBERS = {"First Round": 1, "Second Round": 2}
_ENTRY = re.compile(
    r"(?P<year>20\d{2}) (?P<term>February|September) Entry"
    r"(?: \(Graduate programs only\)| \((?P<number>1st|2nd) Round\))?"
)
_PERIOD = re.compile(
    r"Application Period:\s*(?P<start>[A-Z][a-z]+ \d{1,2})(?:, (?P<year>20\d{2}))?"
    r"\s*\([^)]*\)\s*[–—-]\s*(?P<end>[A-Z][a-z]+ \d{1,2}, 20\d{2})\s*\([^)]*\)"
)
_CONFIRM = re.compile(
    r"(First Round|Second Round)\s*[:：]\s*(20\d\d-\d\d-\d\d)\s*~\s*(20\d\d-\d\d-\d\d)"
)


@dataclass(frozen=True)
class EntryDirectory:
    url: str
    windows: dict[int, DiscoveredWindow]
    legacy: bool = False


def text(node: Tag) -> str:
    return " ".join(node.get_text(" ", strip=True).split())


def _window(entry: re.Match, period: str) -> DiscoveredWindow:
    match = _PERIOD.fullmatch(period)
    if not match:
        raise ValueError(f"NTU missing exact application period for {entry[0]}")
    end = datetime.strptime(match["end"], "%B %d, %Y").date()
    # Same-year ranges can share the final year. Never roll back a year when
    # the opening date is unclear. Also confirm both ISO dates in the directory.
    start = datetime.strptime(
        f"{match['start']} {match['year'] or end.year}", "%B %d %Y"
    ).date()
    if start >= end or (end.year, end.month) >= (
        int(entry["year"]),
        2 if entry["term"] == "February" else 9,
    ):
        raise ValueError(f"NTU invalid application period for {entry[0]}")
    return DiscoveredWindow(
        round=(
            f"International applications round {entry['number'][0]}"
            if entry["number"]
            else "International application round"
        ),
        opens_at=start.isoformat(),
        closes_at=end.isoformat(),
        intake=f"{entry['term']} {entry['year']}",
        applicant_categories=["international-students"],
        source_url=ADMISSIONS_URL,
        opens_at_basis="official",
        opening_evidence=entry[0],
        closing_evidence=period,
    )


def schedules(html: str) -> list[EntryDirectory]:
    """Associate each entry's named directory with its own period cards."""
    soup = BeautifulSoup(html, "html.parser")
    links = {}
    for a in soup.select('a[href*="/requirement/dept.list/"]'):
        entry = _ENTRY.fullmatch(text(a))
        if not entry:
            continue
        key = (entry["year"], entry["term"])
        url = urljoin(ADMISSIONS_URL, str(a["href"]))
        if (
            not re.fullmatch(
                rf"{re.escape(APPLICATION_URL)}/requirement/dept\.list/id/"
                r"[A-Za-z0-9_-]+(?:/fsemester/[12]/fdisplay/[01])?(?:\?lang=en)?",
                url,
            )
            or links.setdefault(key, url) != url
        ):
            raise ValueError(f"NTU invalid directory for {entry[0]}")
    grouped: dict[tuple[str, str], dict[int, DiscoveredWindow]] = {}
    for heading in soup.select("li.info-card h5") or soup.select("h5"):
        entry = _ENTRY.fullmatch(text(heading))
        if not entry:
            continue
        container = heading.find_parent("li")
        if container:
            periods = [
                text(p)
                for p in container.select("p")
                if "Application Period:" in text(p)
            ]
        else:
            # Older single-entry pages place the period immediately after h5.
            sibling = heading.find_next_sibling()
            periods = [text(sibling)] if sibling and sibling.name == "p" else []
        key = (entry["year"], entry["term"])
        if len(periods) != 1 or (entry["term"] == "September" and not entry["number"]):
            raise ValueError(f"NTU ambiguous admission round for {entry[0]}")
        number = int(entry["number"][0]) if entry["number"] else 1
        window = _window(entry, periods[0])
        if grouped.setdefault(key, {}).setdefault(number, window) != window:
            raise ValueError(f"NTU conflicting period for {entry[0]}")
    if not links and len(grouped) == 1 and not soup.select_one("li.info-card, a[href]"):
        key = next(iter(grouped))
        if key[1] == "February" and set(grouped[key]) == {1}:
            return [EntryDirectory(CATALOG_URL, grouped[key], legacy=True)]
    if (
        not links
        or grouped.keys() != links.keys()
        or len(set(links.values())) != len(links)
    ):
        raise ValueError("NTU entry periods and official directory links disagree")
    return [EntryDirectory(links[key], grouped[key]) for key in sorted(grouped)]


def check_directory(soup: BeautifulSoup, entry: EntryDirectory) -> list[int]:
    """Determine column order from the actual table, not from available links."""
    windows = entry.windows
    term, year = next(iter(windows.values())).intake.split()
    first_year = int(year) - int(term == "February")
    academic_year = f"{first_year}/{first_year + 1}"
    titles = {text(node) for node in soup.select("h1")}
    if not titles or not all(
        t.startswith(f"{academic_year} Available ") for t in titles
    ):
        raise ValueError("NTU wrong academic year in programme directory")
    headers = [text(node) for node in soup.select("table thead tr > :is(td, th)")]
    ranges = {}
    for h in soup.select("h4"):
        for label, start, end in _CONFIRM.findall(text(h)):
            if ranges.setdefault(ROUND_NUMBERS[label], (start, end)) != (start, end):
                raise ValueError("NTU conflicting directory dates")
    if not headers and not ranges and entry.legacy:
        return [1]
    columns = [ROUND_NUMBERS.get(label) for label in headers[2:]]
    if len(columns) != len(windows) or set(columns) != set(windows):
        raise ValueError("NTU directory round columns do not match the admission cards")
    if ranges != {n: (w.opens_at, w.closes_at) for n, w in windows.items()}:
        raise ValueError("NTU directory dates disagree with admission cards")
    return columns


def master_link(
    cell: Tag, entry: EntryDirectory, number: int
) -> tuple[str, str] | None:
    anchors = cell.select("a[href]")
    if not anchors:
        return None
    if len(anchors) != 1:
        raise ValueError("NTU ambiguous master’s round cell")
    url = urljoin(entry.url, str(anchors[0]["href"]))
    token = urlparse(entry.url).path.split("/id/")[1].split("/")[0]
    directory = r"[A-Za-z0-9_-]+" if entry.legacy else re.escape(token)
    prefix = rf"{re.escape(APPLICATION_URL)}/requirement/dept"
    if match := re.fullmatch(
        rf"{prefix}\.detail/id/{directory}/degree_key/M/sn/(\d+)", url
    ):
        if int(match[1]) == 0 or text(anchors[0]) == "-":
            return None
        return url, match[1]
    # A division list confirms an institute-level intake only for its explicit
    # semester, round and degree. It does not imply every division admits.
    semester = 2 if entry.windows[number].intake.startswith("February ") else 1
    if match := re.fullmatch(
        rf"{prefix}\.group\.quota/id/{directory}/fsemester/{semester}"
        rf"/fbatch/{number}/degree_key/M/org_dept_id/([1-9]\d*)",
        url,
    ):
        return url, f"dept-{match[1]}"
    raise ValueError("NTU invalid master's link or mismatched directory round")
