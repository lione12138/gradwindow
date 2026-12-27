from __future__ import annotations

import json
import re
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import DiscoveredCatalog, DiscoveredWindow, Fetcher
from .official_catalog import (
    CatalogEntry,
    OfficialCatalogAdapter,
    degree_from,
    normalise,
)

CATALOG_URL = "https://www.usc.edu/graduate-professional/"
APPLICATION_URL = "https://gradadm.usc.edu/"
PSYCH_URL = "https://dornsife.usc.edu/map/admissions/"
DESIGN_URL = "https://iovine-young.usc.edu/apply/graduate/apply-on-campus-msidbt"
_PSYCH = "Applied Psychology (MS)"
_DESIGN = "Integrated Design, Business and Technology (MS)"
_DATE = r"([A-Z][a-z]+ \d{1,2}, 20\d{2})"


class USCAdapter(OfficialCatalogAdapter):
    university_id = "university-of-southern-california"
    school_prefix = "usc"
    institution_name = "University of Southern California"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (PSYCH_URL, DESIGN_URL)
    application_opens_at_basis = "official"
    catalogue_limitation_reason = "USC deadlines vary by programme. Only verified department schedules provide exact dates."
    retrieval_method = "official-unfiltered-graduate-programme-directory"

    def __init__(self, minimum_expected_programmes: int = 380) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        url = CATALOG_URL
        records = []
        seen = set()
        faculties = {}
        for page in range(1, 81):
            soup = BeautifulSoup(fetcher(url), "html.parser")
            cards = _cards(soup)
            if not cards:
                raise ValueError("USC directory page has no records")
            for item, faculty in cards:
                if item.source_url in seen:
                    raise ValueError("USC repeated a catalogue record")
                seen.add(item.source_url)
                if _is_master_programme(item.name):
                    records.append(item)
                    faculties[item.name] = faculty
            nxt = _next_catalogue_page(soup, page)
            if not nxt:
                break
            url = nxt
        else:
            raise ValueError("USC programme pagination did not terminate")
        catalog = self._catalog(records)
        if len(catalog.programmes) != len(records):
            raise ValueError("USC programme IDs collide")
        # The 2026-27 directory contains 670 entries across 67 pages.
        if self.minimum_expected_programmes >= 380 and (
            len(seen) < 670 or not {_PSYCH, _DESIGN} <= faculties.keys()
        ):
            raise ValueError("USC directory is incomplete")
        for row in catalog.programmes:
            if faculties[row.name]:
                row.faculty = faculties[row.name]
                row.department = faculties[row.name]
            if row.name == _PSYCH:
                source, parser = PSYCH_URL, _psych_windows
                row.deadline_text = "USC Applied Psychology lists separate online and campus rounds. Spring online lists a closing date only."
            elif row.name == _DESIGN:
                source, parser = DESIGN_URL, _design_windows
                row.deadline_text = "USC on-campus MSIDBT spring and fall deadlines. Priority applies to merit scholarship consideration."
            else:
                row.deadline_text = "USC deadlines vary by programme. Check the department for exact application dates."
                continue
            try:
                row.windows = parser(fetcher(source))
            except (FetchFailure, ValueError) as exc:
                # Preserve the affected programme's prior candidate and dates.
                row.parse_status = "needs-review"
                row.deadline_text = (
                    "Departmental application dates need fresh verification."
                )
                catalog.diagnostics.setdefault("detailFailedProgrammeIds", []).append(
                    row.id
                )
                catalog.warnings.append(
                    {
                        "reason": "DEPARTMENT_DEADLINE_UNAVAILABLE",
                        "sourceUrl": source,
                        "message": str(exc)[:180],
                    }
                )
                continue
            row.application_url = source
            row.parse_status = "parsed"
            row.retrieval_method = "official-department-application-schedule"
        return catalog

    def extract_entries(self, html: str) -> list[CatalogEntry]:
        return [
            row
            for row, _ in _cards(BeautifulSoup(html, "html.parser"))
            if _is_master_programme(row.name)
        ]


def _cards(soup: BeautifulSoup) -> list[tuple[CatalogEntry, str]]:
    rows = []
    for heading in soup.select("li .item-title"):
        item = heading.find_parent("li")
        name = normalise(heading.get_text(" ", strip=True))
        # Inline references may point to unrelated or archived catalogue years.
        links = [
            str(a["href"])
            for a in item.select("a[href]")
            if re.fullmatch(
                r"https://catalogue\.usc\.edu/preview_program\.php\?(?:catoid=22&)?poid=\d+",
                str(a["href"]),
            )
        ]
        if not name or len(links) != 1:
            raise ValueError("USC programme must link to one official catalogue entry")
        header = item.select_one(".accordion-panel h4")
        faculty = (
            normalise(header.get_text(" ", strip=True).partition("|")[2])
            if header
            else ""
        )
        rows.append((CatalogEntry(name, degree_from(name), links[0]), faculty))
    return rows


def _next_catalogue_page(soup: BeautifulSoup, page: int) -> str | None:
    next_links = [
        a
        for a in soup.select("nav.pager a[href]")
        if "next" in (a.get("rel") or [])
        or a.get_text(" ", strip=True).lower() == "next page"
    ]
    if not next_links:
        return None
    url = urlsplit(urljoin(CATALOG_URL, str(next_links[0]["href"])))
    expected = f"{CATALOG_URL}page/{page + 1}/"
    if len(next_links) != 1 or url._replace(query="", fragment="").geturl() != expected:
        raise ValueError("Unexpected USC catalogue pagination")
    return expected


def _window(
    source: str, intake: str, label: str, start: str, end: str
) -> DiscoveredWindow:
    opens, closes = (datetime.strptime(s, "%B %d, %Y").date() for s in (start, end))
    closing_year = 2026 if intake == "Spring 2027" else 2027
    opening_year = 2027 if label == "Online deadline" else 2026
    if closes.year != closing_year or opens.year != opening_year or opens >= closes:
        raise ValueError("USC application dates conflict with intake")
    return DiscoveredWindow(
        round=label,
        applicant_categories=["all"],
        intake=intake,
        opens_at=opens.isoformat(),
        closes_at=closes.isoformat(),
        source_url=source,
        opens_at_basis="official",
    )


def _psych_windows(html: str) -> list[DiscoveredWindow]:
    soup = BeautifulSoup(html, "html.parser")
    if (
        not soup.title
        or "Master of Science in Applied Psychology" not in soup.title.text
    ):
        raise ValueError("USC Applied Psychology guide changed")
    tables = [
        t
        for t in soup.select("table")
        if "Application Deadlines" in t.get_text(" ", strip=True)
    ]
    if len(tables) != 1:
        raise ValueError("Missing USC psychology deadline table")
    rows = [
        [normalise(c.get_text(" ", strip=True)) for c in tr.select("td,th")]
        for tr in tables[0].select("tr")
    ]
    if (
        len(rows) != 3
        or any(len(r) != 3 for r in rows)
        or rows[0][:2] != ["Modality", "Application Deadlines"]
        or [r[0] for r in rows[1:]] != ["On Campus", "Online"]
    ):
        raise ValueError("USC psychology modality columns changed")
    campus = re.fullmatch(
        rf"Fall 2027 Application Opens {_DATE} Priority Consideration: {_DATE} Regular Decision: {_DATE}",
        rows[1][1],
    )
    online = re.fullmatch(
        rf"Spring 2027 Deadline: {_DATE} Summer 2027 Opens: {_DATE}; Deadline: {_DATE} Fall 2027 Opens: {_DATE}; Deadline: {_DATE}",
        rows[2][1],
    )
    if not campus or not online:
        raise ValueError("USC psychology dates changed")
    windows = [
        _window(
            PSYCH_URL,
            "Fall 2027",
            "On campus priority consideration",
            campus[1],
            campus[2],
        ),
        _window(
            PSYCH_URL, "Fall 2027", "On campus regular decision", campus[1], campus[3]
        ),
        _window(PSYCH_URL, "Summer 2027", "Online deadline", online[2], online[3]),
        _window(PSYCH_URL, "Fall 2027", "Online deadline", online[4], online[5]),
    ]
    if (
        windows[0].closes_at >= windows[1].closes_at
        or windows[2].closes_at > windows[3].opens_at
    ):
        raise ValueError("USC psychology rounds out of order")
    return windows


def _design_windows(html: str) -> list[DiscoveredWindow]:
    return _design_schedule(html)[0]


def _design_schedule(html: str) -> tuple[list[DiscoveredWindow], list[str]]:
    try:
        (script,) = BeautifulSoup(html, "html.parser").select("script#__NEXT_DATA__")
        page = json.loads(script.get_text())["props"]["pageProps"]["page"]
        sections = [
            block["primary"]["text"]
            for block in page["data"]["body"]
            if isinstance(block.get("primary", {}).get("text"), list)
        ]
        texts = [
            [normalise(r.get("text", "")) for r in section] for section in sections
        ]
        (section,) = [t for t in texts if t and t[0] == "How to Apply"]
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Missing USC design application guide") from exc
    if page.get("uid") != "apply-on-campus-msidbt":
        raise ValueError("USC design application route changed")
    windows = []
    excerpts = []
    for intake in ("Spring 2027", "Fall 2027"):
        title = f"For {intake}"
        if section.count(title) != 1:
            raise ValueError("USC design terms changed")
        i = section.index(title) + 1
        dates = re.fullmatch(
            rf"Applications for {intake} open on {_DATE}\. Apply via USC's Graduate Application portal\. "
            rf"{_DATE} \(EOD, Pacific Time\) is the Priority Application Deadline for guaranteed departmental merit scholarship consideration\. "
            rf"{_DATE} \(EOD, Pacific Time\) is the Final Application Deadline\.",
            " ".join(section[i : i + 3]),
        )
        if not dates:
            raise ValueError("USC on-campus design deadlines changed")
        windows.extend(
            [
                _window(
                    DESIGN_URL,
                    intake,
                    "On-campus merit scholarship priority",
                    dates[1],
                    dates[2],
                ),
                _window(
                    DESIGN_URL, intake, "On-campus final deadline", dates[1], dates[3]
                ),
            ]
        )
        if windows[-2].closes_at >= windows[-1].closes_at:
            raise ValueError("USC design rounds out of order")
        for deadline in section[i + 1 : i + 3]:
            excerpts.append("\n".join((title, section[i], deadline)))
    return windows, excerpts


def monitored_design_schedule(html: str, records: list[dict]) -> tuple[str, dict]:
    """Read the official embedded application guide, scoped to each on-campus round."""
    windows, excerpts = _design_schedule(html)
    contexts = {}
    for row in records:
        if (
            row.get("universityId") != USCAdapter.university_id
            or row.get("scopeType") != "programme"
            or row.get("scopeId")
            != "usc-integrated-design-business-and-technology-ms-ms"
            or row.get("sourceUrl") != DESIGN_URL
            or row.get("applicationUrl") != DESIGN_URL
        ):
            raise ValueError("USC design programme or application route changed")
        for window, excerpt in zip(windows, excerpts, strict=True):
            if (
                row.get("intake") == window.intake
                and row.get("round") == window.round
                and row.get("applicantCategories") == window.applicant_categories
                and row.get("opensAt") == window.opens_at
                and row.get("closesAt") == window.closes_at
                and row.get("deadlineSemantics", "on") == "on"
            ):
                title, opening, closing = excerpt.splitlines()
                contexts[row["id"]] = {
                    "contentSelector": "script#__NEXT_DATA__ > page.data.body > How to Apply",
                    "excerpt": excerpt,
                    "matchedTextBefore": title,
                    "matchedText": opening,
                    "matchedTextAfter": closing,
                }
                break
        else:
            raise ValueError("USC design application window needs fresh verification")
    return "\n".join(excerpts), contexts


_MASTER_DEGREE_CODES = {
    "IPPM",
    "LLM",
    "MA",
    "MAARS",
    "MAAS",
    "MACC",
    "MACM",
    "MARCH",
    "MAT",
    "MBA",
    "MBS",
    "MBT",
    "MBV",
    "MBTECH",
    "MCG",
    "MCL",
    "MCM",
    "MDR",
    "MED",
    "MFA",
    "MHA",
    "MHC",
    "MITLE",
    "MLARCH",
    "MMLIS",
    "MM",
    "MMS",
    "MNLM",
    "MPA",
    "MPAP",
    "MPD",
    "MPDS",
    "MPH",
    "MPP",
    "MRED",
    "MS",
    "MSAB",
    "MSL",
    "MSM",
    "MSN-FNP",
    "MSW",
    "MUP",
    "MVA",
}
_DEGREE_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9-])([A-Za-z][A-Za-z0-9-]{1,12})(?![A-Za-z0-9-])"
)


def _is_master_programme(name: str) -> bool:
    if re.search(r"\bmaster\s+(?:of|in)\b", name, re.IGNORECASE):
        return True
    return any(
        match.group(1).upper() in _MASTER_DEGREE_CODES
        for match in _DEGREE_CODE_RE.finditer(name)
    )
