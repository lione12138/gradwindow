from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .official_catalog import normalise, slug

CATALOG_URL = "https://catalog.ucsf.edu/programs/"
APPLICATION_URL = "https://gradapp.ucsf.edu/register/apply"
TIMELINE_URL = "https://graduate.ucsf.edu/admission/program-application-timelines"
GLOBAL_URL = "https://globalhealthsciences.ucsf.edu/education/masters/admissions/"
CLINICAL_URL = "https://epibiostatlearning.ucsf.edu/clin-epi-application-overview"
GLOBAL = "Global Health Sciences, MS"
PART_TIME = GLOBAL + " (Part-time)"
AI = "AI and Computational Drug Discovery and Development, MS"
RSDI = "Regulatory Science and Digital Innovation, MS"
CLINICAL = "Clinical and Epidemiological Research, MS"
HISTORY = "History of Health Sciences, MA"
ORAL = "Oral and Craniofacial Sciences, MS"
JOINT = {
    "Translational Medicine, MTM": "https://mtm.berkeley.edu/admissions/",
    "Health Policy and Law, MS": "https://www.uclawsf.edu/admissions/hpl/apply/",
}
# The master's schedule and department pages disagree on these programmes.
# UCSF instructs applicants to follow the department. Do not transfer dates
# from the general Global Health page to a separate part-time intake.
DEPARTMENT_DATES = {GLOBAL, PART_TIME, CLINICAL}
_DATE = r"([A-Z][a-z]+ \d{1,2}, 20\d\d)"


class UCSFAdapter(BaseProgrammeAdapter):
    university_id = "university-of-california-san-francisco"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (APPLICATION_URL, TIMELINE_URL, GLOBAL_URL, CLINICAL_URL)
    retrieval_method = "official-ucsf-degree-directory-and-application-form"

    def __init__(self, minimum_expected_programmes: int = 13) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        # Slate's old masters tab only contains a few undated legacy entries.
        # The academic directory also includes restricted and joint degrees.
        directory = _directory(fetcher(CATALOG_URL))
        form = _options(fetcher(APPLICATION_URL))
        if (
            form - directory.keys() - {PART_TIME, RSDI}
            or not {GLOBAL, PART_TIME, AI} <= form
        ):
            raise ValueError(
                "UCSF master's application options disagree with catalogue"
            )
        if self.minimum_expected_programmes == 13 and (
            len(directory) != 11
            or len(form) != 9
            or set(directory) - form != {HISTORY, ORAL, *JOINT}
            or RSDI not in form
        ):
            raise ValueError("UCSF academic or application directory coverage changed")
        directory[PART_TIME] = directory[GLOBAL]
        if RSDI in form:
            directory[RSDI] = APPLICATION_URL
        if len(directory) < self.minimum_expected_programmes:
            raise ValueError("UCSF master's directory is incomplete")

        failed = set()
        windows = {}
        try:
            windows.update(_timeline(fetcher(TIMELINE_URL), form))
        except FetchFailure:
            failed.update(form - DEPARTMENT_DATES)
        for name, url, parser in [
            (GLOBAL, GLOBAL_URL, _global),
            (CLINICAL, CLINICAL_URL, _clinical),
        ]:
            if name not in form:
                continue
            try:
                windows[name] = parser(fetcher(url))
            except FetchFailure:
                failed.add(name)

        rows = []
        for name, source in sorted(directory.items()):
            application = APPLICATION_URL
            detail = "UCSF degree listing. An application form option alone does not establish an application window."
            if name in JOINT:
                application = JOINT[name]
                if not BeautifulSoup(fetcher(source), "html.parser").find(
                    "a", href=application
                ):
                    raise ValueError("UCSF joint admissions link changed")
                detail = "Joint degree with a separate partner application. No UCSF-wide dates apply."
            elif name in {HISTORY, ORAL}:
                text = _text(fetcher(source))
                application = source
                if name == HISTORY:
                    if (
                        "not accepting applications for the History of Health Sciences MA"
                        not in text
                    ):
                        raise ValueError("UCSF history admissions status changed")
                    detail = "History MA is not accepting applications. No reopening date is specified."
                else:
                    if (
                        "Only students accepted and enrolled in a UCSF School of Dentistry residency program"
                        not in text
                    ):
                        raise ValueError("UCSF oral sciences eligibility changed")
                    detail = "Only enrolled UCSF dentistry residents are eligible."
            elif name == PART_TIME:
                detail = "The department and central timelines disagree. Verify the part-time route separately."
            elif name in failed:
                detail = "Official schedule unavailable on this check. Preserve prior observations for review."
            periods = windows.get(name, [])
            if periods:
                detail = (
                    "Official application periods for "
                    + name
                    + ". "
                    + " ".join(
                        f"{w.intake} {w.round} {w.opens_at} to {w.closes_at}."
                        for w in periods
                    )
                )
            rows.append(
                DiscoveredProgramme(
                    id=f"ucsf-{slug(name)}",
                    name=name,
                    degree_type=name.split(", ")[-1].split()[0],
                    faculty="UCSF Graduate Division",
                    department="UCSF Graduate Division",
                    source_url=source,
                    application_url=application,
                    windows=periods,
                    deadline_text=detail,
                    parse_status="parsed" if periods else "no-deadline",
                    admission_route="restricted-master" if name == ORAL else None,
                    retrieval_method=self.retrieval_method,
                    evidence_quality="official-full-text",
                )
            )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=rows,
            diagnostics={
                "detailFailedProgrammeIds": sorted(f"ucsf-{slug(n)}" for n in failed)
            },
        )


def _text(html: str) -> str:
    return normalise(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))


def _directory(html: str) -> dict[str, str]:
    rows = {}
    for link in BeautifulSoup(html, "html.parser").select("main .az_sitemap a[href]"):
        match = re.fullmatch(
            r"(.+) \((MS|MA|MTM)\)", normalise(link.get_text(" ", strip=True))
        )
        if not match:
            continue
        url = urljoin(CATALOG_URL, str(link["href"]))
        name = f"{match[1]}, {match[2]}".replace(
            "Artificial Intelligence and Computational Drug",
            "AI and Computational Drug",
        )
        if name in rows or not re.fullmatch(
            re.escape(CATALOG_URL) + r"[a-z0-9-]+/", url
        ):
            raise ValueError("UCSF duplicate degree or unexpected catalogue host")
        rows[name] = url
    return rows


def _options(html: str) -> set[str]:
    # Slate emits empty optgroup labels followed by sibling option tags.
    soup = BeautifulSoup(html, "html.parser")
    groups = soup.select('select optgroup[label="Master\'s"]')
    if len(groups) != 1:
        raise ValueError("UCSF master's application list missing")
    rows = set()
    for option in groups[0].find_parent("select").select("option"):
        if option.find_previous("optgroup") is groups[0]:
            name = normalise(option.get_text(" ", strip=True))
            if not re.fullmatch(r".+, MS(?: \(Part-time\))?", name) or name in rows:
                raise ValueError("UCSF unexpected degree in master's options")
            rows.add(name)
    return rows


def _window(
    source: str,
    term: str,
    opening: str,
    closing: str,
    round_name: str = "Application deadline",
) -> DiscoveredWindow:
    a, b = (datetime.strptime(t, "%B %d, %Y").date() for t in (opening, closing))
    year = int(term[-4:])
    if a >= b or b.year not in (year - 1, year) or a.year < year - 1:
        raise ValueError("UCSF dates disagree with intake")
    return DiscoveredWindow(
        round=round_name,
        intake=term,
        opens_at=a.isoformat(),
        closes_at=b.isoformat(),
        source_url=source,
        opens_at_basis="official",
        applicant_categories=["all"],
    )


def _timeline(html: str, form: set[str]) -> dict[str, list[DiscoveredWindow]]:
    soup = BeautifulSoup(html, "html.parser")
    heading = next(
        (
            h
            for h in soup.select("h2,h3")
            if h.get_text(strip=True).replace("’", "'") == "Master's Programs"
        ),
        None,
    )
    table = heading.find_next(["table", "h2", "h3"]) if heading else None
    if not table or table.name != "table":
        raise ValueError("UCSF master's timeline missing")
    rows = table.find_all("tr")
    if not rows or [
        normalise(re.sub(r"\d", "", c.get_text(" ", strip=True)))
        for c in rows[0].select("th,td")
    ] != ["Program Name", "Entry Term", "Open Date", "Close Date"]:
        raise ValueError("UCSF timeline columns changed")
    seen = set()
    windows = {}
    for row in rows[1:]:
        cells = [normalise(c.get_text(" ", strip=True)) for c in row.select("td,th")]
        if len(cells) != 4:
            raise ValueError("UCSF timeline row incomplete")
        name = re.sub(r",? MS\b", ", MS", cells[0])
        term = re.fullmatch(r"(Summer|Fall|Spring) [ʼ’'](\d\d)", cells[1])
        if name not in form or name in seen or not term:
            raise ValueError("UCSF timeline and application routes disagree")
        seen.add(name)
        if name in DEPARTMENT_DATES:
            continue
        dates = []
        for stamp in cells[2:]:
            val = datetime.strptime(stamp, "%A, %B %d, %Y")
            if not stamp.startswith(val.strftime("%A,")):
                raise ValueError("UCSF timeline weekday changed")
            dates.append(stamp.split(", ", 1)[1])
        windows[name] = [_window(TIMELINE_URL, f"{term[1]} 20{term[2]}", *dates)]
    if seen != form:
        raise ValueError("UCSF incomplete application timeline")
    return windows


def _global(html: str) -> list[DiscoveredWindow]:
    text = _text(html)
    m = re.search(
        r"Timeline "
        + _DATE
        + r" Application opens for the 2027-2028 academic year "
        + _DATE
        + r" Priority deadline for merit and holistic scholarship consideration "
        + _DATE
        + r" Application deadline September 2027 Admitted students begin courses",
        text,
    )
    if (
        not m
        or "Master of Science in Global Health" not in text
        or not BeautifulSoup(html, "html.parser").find("a", href=APPLICATION_URL)
    ):
        raise ValueError("UCSF Global Health timeline needs review")
    return [_window(GLOBAL_URL, "Fall 2027", m[1], m[3])]


def _clinical(html: str) -> list[DiscoveredWindow]:
    text = _text(html)
    m = re.search(
        _DATE
        + r": Application period opens for the 2027-28 year "
        + _DATE
        + r": Priority deadline [^0-9]{0,450}?"
        + _DATE
        + r": Final Master's application deadline",
        text.replace("’", "'"),
    )
    if (
        not m
        or "Mid-July 2027" not in text
        or "Clinical and Epidemiological" not in text
    ):
        raise ValueError("UCSF clinical research timeline needs review")
    windows = [
        _window(CLINICAL_URL, "Summer 2027", m[1], m[2], "Priority deadline"),
        _window(CLINICAL_URL, "Summer 2027", m[1], m[3], "Final deadline"),
    ]
    if windows[0].closes_at >= windows[1].closes_at:
        raise ValueError("UCSF clinical research deadline order changed")
    return windows
