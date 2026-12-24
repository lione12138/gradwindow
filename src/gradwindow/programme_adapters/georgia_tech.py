from __future__ import annotations

import json
import re
from datetime import datetime

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .official_catalog import normalise, slug

CATALOG_URL = "https://gradapp.gatech.edu/portal/program-info?cmd=get-programs"
APPLICATION_URL = "https://grad.gatech.edu/admissions"
DETAIL_URL = (
    "https://gradapp.gatech.edu/portal/program-info?cmd=view-program&program={}"
)
EXISTING_COMPUTER_SCIENCE_ID = "gatech-computer-science-ms"
MANAGEMENT_URL = (
    "https://www.scheller.gatech.edu/explore-programs/ms-management/"
    "on-campus/admissions/index.html"
)


class GeorgiaTechAdapter(BaseProgrammeAdapter):
    university_id = "georgia-institute-of-technology"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (APPLICATION_URL, MANAGEMENT_URL)
    minimum_expected_programmes = 105

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        payload = fetcher(CATALOG_URL)
        fetcher(APPLICATION_URL)
        catalog = self.parse_catalog(payload)
        for programme in catalog.programmes:
            if (
                programme.id == "gatech-major-in-management-atlanta-master"
                and programme.name == "Major in Management"
                and programme.department == "Management"
                and programme.faculty == "Scheller (Business)"
            ):
                try:
                    detail = fetcher(MANAGEMENT_URL)
                except Exception as exc:
                    reason = (
                        f"Scheller admissions page unavailable: {type(exc).__name__}"
                    )
                else:
                    _management_rounds(programme, detail)
                    if any(w.opens_at for w in programme.windows):
                        continue
                    reason = (
                        "Scheller rounds missing or inconsistent with the directory."
                    )
                catalog.warnings.append({"sourceUrl": MANAGEMENT_URL, "reason": reason})
                catalog.diagnostics["detailFailedProgrammeIds"] = [programme.id]
        return catalog

    def parse_catalog(self, payload: str) -> DiscoveredCatalog:
        document = json.loads(payload)
        rows = document.get("row", [])
        if not isinstance(rows, list):
            raise ValueError("Georgia Tech programme portal returned invalid rows")

        programmes: dict[str, DiscoveredProgramme] = {}
        for row in rows:
            if not isinstance(row, dict) or row.get("level") != "Masters":
                continue
            name = normalise(str(row.get("name", "")))
            campus = normalise(str(row.get("campus", "")))
            guid = normalise(str(row.get("guid", "")))
            if not name or not campus or not guid:
                continue
            display_name = name if campus == "Atlanta" else f"{name} ({campus})"
            programme_id = f"gatech-{slug(name)}-{slug(campus)}-master"
            if name == "Computer Science" and campus == "Atlanta":
                programme_id = EXISTING_COMPUTER_SCIENCE_ID
            source_url = DETAIL_URL.format(guid)
            terms = {
                str(term.get("ayt_guid", "")): normalise(str(term.get("name", "")))
                for term in row.get("terms", [])
                if isinstance(term, dict)
            }
            windows = [
                DiscoveredWindow(
                    round="Application deadline",
                    intake=terms.get(str(deadline.get("ayt_guid", ""))) or None,
                    opens_at=None,
                    closes_at=_iso_date(str(deadline.get("date", ""))),
                    source_url=source_url,
                )
                for deadline in row.get("deadlines", [])
                if isinstance(deadline, dict) and deadline.get("date")
            ]
            programmes[programme_id] = DiscoveredProgramme(
                id=programme_id,
                name=display_name,
                degree_type="Master",
                faculty=normalise(str(row.get("unit_college", "")))
                or "Georgia Institute of Technology",
                department=normalise(str(row.get("unit", "")))
                or "Georgia Institute of Technology",
                source_url=source_url,
                application_url=source_url,
                windows=windows,
                deadline_text=(
                    "The official Georgia Tech portal publishes exact closing "
                    "deadlines for this programme, but no exact opening date. "
                    "The incomplete windows remain unpublished and monitored."
                ),
                parse_status="incomplete" if windows else "no-deadline",
                retrieval_method="official-graduate-admissions-json",
                evidence_quality="official-full-text",
            )

        result = sorted(programmes.values(), key=lambda item: item.name.casefold())
        if len(result) < self.minimum_expected_programmes:
            raise ValueError(
                "Georgia Tech's official portal contained "
                f"{len(result)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=result)


def _iso_date(value: str) -> str:
    return datetime.strptime(value.strip(), "%m/%d/%Y").date().isoformat()


def _management_rounds(programme: DiscoveredProgramme, html: str) -> None:
    """Only replace a matching portal term with a complete, linked Scheller table."""
    soup = BeautifulSoup(html, "html.parser")
    titles = [normalise(h.get_text(" ", strip=True)) for h in soup.select("h2")]
    if "M.S. Major in Management Admissions" not in titles:
        return
    headings = soup.find_all("h2", string=re.compile(r"^Fall 20\d\d Admissions$"))
    if len(headings) != 1:
        return
    intake = headings[0].get_text(strip=True).removesuffix(" Admissions")
    section = headings[0].find_parent("section")
    if not section or not section.find("a", href=programme.application_url):
        return
    term = [w for w in programme.windows if w.intake == intake]
    if len(term) != 1 or len(section.select("table")) != 1:
        return
    paragraphs = [normalise(p.get_text(" ", strip=True)) for p in section.select("p")]
    text = " ".join(p for p in paragraphs if p != "Start Your Application")
    match = re.fullmatch(
        r"(?:The M\.S\. Major in Management program enrolls once per year and begins in the fall\. )?"
        rf"Applications for {intake} open ([A-Za-z]+ \d{{1,2}}, 20\d\d)\. "
        r"Any applications submitted after ([A-Za-z]+ \d{1,2}, 20\d\d) will be reviewed on a rolling basis\. "
        r"International applicants are encouraged to apply by Round 2\.",
        text,
    )
    if not match:
        return
    rows = [
        [normalise(c.get_text(" ", strip=True)) for c in tr.select("th,td")]
        for tr in section.select("table tr")
    ]
    if len(rows) != 5 or rows[0] != [
        "Round",
        "Application Deadline",
        "Decision Notification",
        "Enrollment Deadline",
    ]:
        return
    year = int(intake[-4:])
    windows = []
    try:
        opening = datetime.strptime(match[1], "%B %d, %Y").date()
        if opening.year != year - 1 or match[2] != rows[-1][1]:
            return
        previous = opening
        for number, row in enumerate(rows[1:], 1):
            if len(row) != 4 or row[0] != str(number):
                return
            closing = datetime.strptime(row[1], "%B %d, %Y").date()
            if (
                closing <= previous
                or closing.isoformat() > term[0].closes_at
                or closing.year > year
            ):
                return
            previous = closing
            windows.append(
                DiscoveredWindow(
                    round=f"Round {number}",
                    opens_at=opening.isoformat(),
                    opens_at_basis="official",
                    closes_at=closing.isoformat(),
                    intake=intake,
                    source_url=MANAGEMENT_URL,
                )
            )
    except (IndexError, ValueError):
        return
    # The later portal date is not an additional round. Keep other cycles intact.
    programme.windows = [w for w in programme.windows if w.intake != intake] + windows
    programme.deadline_text = (
        text
        + " Application deadlines: "
        + ", ".join(f"Round {r[0]}: {r[1]}" for r in rows[1:])
    )
    programme.parse_status = "parsed" if len(programme.windows) == 4 else "incomplete"
    programme.retrieval_method = "official-graduate-admissions-json-and-scheller-html"
