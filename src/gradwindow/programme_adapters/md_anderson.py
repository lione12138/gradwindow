from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

CATALOG_URL = (
    "https://www.mdanderson.org/education-training/degree-granting-schools.html"
)
APPLICATION_URL = "https://apply.uth.edu/"
_BASE = (
    "https://www.mdanderson.org/education-training/degree-granting-schools/"
    "school-of-health-professions/prospective-students/"
)
DIAGNOSTIC_URL = f"{_BASE}diagnostic-genetics-application.html"
DOSIMETRY_URL = f"{_BASE}medical-dosimetry-application.html"
RADIOLOGIC_URL = f"{_BASE}radiologic-sciences-application.html"
GSBS_URL = "https://gsbs.uth.edu/admissions/admissions-and-deadlines"
GSBS_APPLY = "https://apply.gsbs.uth.edu/apply"
_SHP = {
    "Diagnostic Genetics and Genomics": DIAGNOSTIC_URL,
    "M.S. in Medical Dosimetry": DOSIMETRY_URL,
    "Radiologic Sciences": RADIOLOGIC_URL,
}
_GSBS = {
    "Individualized MS Program in Biomedical Sciences": "MS Biomedical Sciences - All",
    "Genetic Counseling": "MS Genetic Counseling - All",
    "Medical Physics": "Medical Physics PhD/SMS - All",
}
_DATE = r"[A-Za-z]+\.? \d{1,2}, 20\d{2}"


class MDAndersonAdapter:
    university_id = "university-of-texas-md-anderson-cancer-center"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL, *_SHP.values(), GSBS_URL)
    retrieval_method = "official-degree-programme-and-application-pages"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        rows = _catalogue_rows(fetcher(CATALOG_URL))
        guidance = _gsbs_guidance(fetcher(GSBS_URL))
        windows = {
            "Diagnostic Genetics and Genomics": _diagnostic_windows(
                fetcher(DIAGNOSTIC_URL)
            ),
            "M.S. in Medical Dosimetry": _dosimetry_windows(fetcher(DOSIMETRY_URL)),
            "Radiologic Sciences": _radiologic_windows(fetcher(RADIOLOGIC_URL)),
        }
        programmes = []
        for name, source in rows:
            periods = windows.get(name, [])
            if periods:
                detail = " ".join(
                    f"{w.intake} {w.round}: {w.opens_at} to {w.closes_at}."
                    for w in periods
                )
            else:
                detail = guidance[name]
            programmes.append(
                DiscoveredProgramme(
                    id=f"md-anderson-{slug(name)}-master",
                    name=name,
                    degree_type="MS",
                    faculty="School of Health Professions"
                    if name in _SHP
                    else "MD Anderson UTHealth Houston Graduate School",
                    department=name,
                    source_url=source,
                    application_url=_SHP.get(name, GSBS_APPLY),
                    windows=periods,
                    deadline_text=detail,
                    parse_status="parsed" if periods else "no-deadline",
                    retrieval_method=self.retrieval_method,
                    evidence_quality="official-full-text",
                )
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _catalogue_rows(html: str) -> list[tuple[str, str]]:
    rows = {}
    soup = BeautifulSoup(html, "html.parser")
    for h in soup.select("h4"):
        section = h.find_previous("h3")
        if not section:
            continue
        title = normalise(section.get_text(" ", strip=True))
        if title not in ("Graduate Programs", "M.S. Programs of Study"):
            continue
        name = normalise(h.get_text(" ", strip=True))
        link = h.find_parent("a", href=True)
        is_shp = title == "Graduate Programs"
        if not link or name in rows or name not in (_SHP if is_shp else _GSBS):
            raise ValueError("MD Anderson master's degree roster changed")
        url = urljoin(CATALOG_URL, str(link["href"]))
        parsed = urlsplit(url)
        host = "www.mdanderson.org" if is_shp else "gsbs.uth.edu"
        if parsed.netloc != host or parsed.scheme != "https":
            raise ValueError("MD Anderson degree link is not official")
        rows[name] = url
    if set(rows) != set(_SHP) | set(_GSBS):
        raise ValueError("MD Anderson master's catalogue incomplete")
    return sorted(rows.items(), key=lambda r: r[0].casefold())


def _gsbs_guidance(html: str) -> dict[str, str]:
    # These tables give month/day cutoffs only. The application site does not
    # establish an exact opening for each of these three MS programmes.
    soup = BeautifulSoup(html, "html.parser")
    if not soup.find(
        "a", href=GSBS_APPLY
    ) or "only admit once a year for Fall admissions" not in normalise(
        soup.get_text(" ", strip=True)
    ):
        raise ValueError("MD Anderson GSBS application route or intake changed")
    result = {}
    for table in soup.select("table"):
        rows = [
            [normalise(c.get_text(" ", strip=True)) for c in r.select("th,td")]
            for r in table.select("tr")
        ]
        if not rows or rows[0] != [
            "Applicant Type",
            "Priority Deadline",
            "Final Deadline",
        ]:
            continue
        for cells in rows[1:]:
            if len(cells) == 3 and cells[0] in _GSBS.values():
                if cells[0] in result or not cells[2]:
                    raise ValueError("Ambiguous GSBS deadline")
                result[cells[0]] = (
                    f"Fall admission. Priority: {cells[1]}. Final: {cells[2]}. Confirm cycle and opening at {GSBS_URL}"
                )
    if set(result) != set(_GSBS.values()):
        raise ValueError("GSBS MS application guidance changed")
    return {name: result[label] for name, label in _GSBS.items()}


def _terms(html: str) -> dict[str, list[str]]:
    cycles = {}
    for h in BeautifulSoup(html, "html.parser").select("h3"):
        match = re.fullmatch(
            r"((?:Spring|Fall) 20\d{2}) Admission(?: Process)?(?: \(.*\))?",
            normalise(h.get_text(" ", strip=True)),
        )
        if not match:
            continue
        block = h.find_next_sibling()
        if block is None or block.name != "ul" or match[1] in cycles:
            raise ValueError("Ambiguous MD Anderson admission term")
        cycles[match[1]] = [
            normalise(li.get_text(" ", strip=True))
            for li in block.find_all("li", recursive=False)
        ]
    if not cycles:
        raise ValueError("MD Anderson admission section missing")
    return cycles


def _date(text: str) -> str:
    value = re.sub(r"\bSept\b", "Sep", text.replace(".", ""))
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unsupported MD Anderson date: {text}")


def _entry(rows: list[str], label: str, *, date_first: bool = False) -> str:
    pattern = rf"({_DATE}) {label}" if date_first else rf"{label} ({_DATE})"
    dates = [_date(m[1]) for s in rows if (m := re.fullmatch(pattern, s, re.I))]
    if len(dates) != 1:
        raise ValueError(f"Missing or ambiguous MD Anderson date for {label}")
    return dates[0]


def _window(label: str, start: str, end: str, term: str, url: str) -> DiscoveredWindow:
    year = int(term[-4:])
    final_year = year - 1 if term.startswith("Spring") else year
    if int(start[:4]) != year - 1 or int(end[:4]) != final_year or start >= end:
        raise ValueError("MD Anderson dates conflict with intake")
    return DiscoveredWindow(
        round=label,
        applicant_categories=["all"],
        opens_at=start,
        closes_at=end,
        intake=term,
        source_url=url,
        opens_at_basis="official",
    )


def _diagnostic_windows(html: str) -> list[DiscoveredWindow]:
    windows = []
    for term, items in _terms(html).items():
        start = _entry(items, "Applications open", date_first=True)
        priority = _entry(
            items, r"Priority applications deadline(?:;.*)?", date_first=True
        )
        end = _entry(items, "Applications close", date_first=True)
        if not term.startswith("Fall") or priority >= end:
            raise ValueError("MD Anderson diagnostic genetics cycle changed")
        windows.extend(
            [
                _window("Priority deadline", start, priority, term, DIAGNOSTIC_URL),
                _window("Final deadline", start, end, term, DIAGNOSTIC_URL),
            ]
        )
    return windows


def _dosimetry_windows(html: str) -> list[DiscoveredWindow]:
    windows = []
    for term, items in _terms(html).items():
        start = _entry(items, "Accepting applications")
        end = _entry(items, "Application deadline")
        windows.append(
            _window(term.split()[0] + " admission", start, end, term, DOSIMETRY_URL)
        )
    return windows


def _radiologic_windows(html: str) -> list[DiscoveredWindow]:
    windows = []
    for term, items in _terms(html).items():
        periods = [
            m
            for item in items
            if (
                m := re.fullmatch(
                    r"Accepting applications ([A-Za-z]+\.? \d{1,2})\s*[-–—]\s*([A-Za-z]+\.? \d{1,2}), (20\d{2})",
                    item,
                )
            )
        ]
        if len(periods) != 1 or not term.startswith("Spring"):
            raise ValueError("MD Anderson radiologic application range changed")
        start, end, year = periods[0].groups()
        windows.append(
            _window(
                "Spring admission",
                _date(f"{start}, {year}"),
                _date(f"{end}, {year}"),
                term,
                RADIOLOGIC_URL,
            )
        )
    return windows
