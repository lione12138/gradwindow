from __future__ import annotations

import json
import re
from datetime import date, datetime

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .georgia_tech_routes import ROUTE_URLS, enrich_routes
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
MBA_BASE = "https://www.scheller.gatech.edu/explore-programs/mba-programs/"
EVENING_FAQ = MBA_BASE + "evening-mba/faqs/index.html"
EVENING_RESTRICTION = "No, we do not issue F-1 or J-1 visas for Evening MBA students."
MBA_ROUTES = {
    "gatech-business-administration-full-time-mba-atlanta-master": (
        "Full-time",
        MBA_BASE + "full-time-mba/admissions/index.html",
    ),
    "gatech-business-administration-evening-mba-mba-evening-master": (
        "Evening",
        MBA_BASE + "evening-mba/admissions/index.html",
    ),
}
ONLINE_MANAGEMENT_GUID = "43e2fb9b-c445-b552-dfe6-3c7d2a5594e5"


class GeorgiaTechAdapter(BaseProgrammeAdapter):
    university_id = "georgia-institute-of-technology"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (
        APPLICATION_URL,
        MANAGEMENT_URL,
        EVENING_FAQ,
        *(route[1] for route in MBA_ROUTES.values()),
        *ROUTE_URLS,
    )
    minimum_expected_programmes = 105

    def parse_catalog_from_fetcher(
        self, fetcher: Fetcher, *, today: date | None = None
    ) -> DiscoveredCatalog:
        today = today or date.today()
        payload = fetcher(CATALOG_URL)
        fetcher(APPLICATION_URL)
        catalog = self.parse_catalog(payload)
        for programme in catalog.programmes:
            if (
                programme.department != "Management"
                or programme.faculty != "Scheller (Business)"
            ):
                continue
            mba = MBA_ROUTES.get(programme.id)
            if mba:
                url = mba[1]
            elif (
                programme.id == "gatech-major-in-management-atlanta-master"
                and programme.name == "Major in Management"
            ):
                url = MANAGEMENT_URL
            else:
                continue
            try:
                detail = fetcher(url)
                if mba and mba[0] == "Evening":
                    faq = BeautifulSoup(fetcher(EVENING_FAQ), "html.parser")
                    if EVENING_RESTRICTION not in normalise(
                        faq.get_text(" ", strip=True)
                    ):
                        detail = ""
            except Exception as exc:
                reason = f"Scheller admissions page unavailable: {type(exc).__name__}"
            else:
                if mba:
                    if _mba_rounds(programme, detail, *mba, today=today):
                        continue
                else:
                    _management_rounds(programme, detail)
                    if any(w.opens_at for w in programme.windows):
                        continue
                reason = "Scheller rounds missing or inconsistent with the directory."
            catalog.warnings.append({"sourceUrl": url, "reason": reason})
            catalog.diagnostics.setdefault("detailFailedProgrammeIds", []).append(
                programme.id
            )
        enrich_routes(catalog, fetcher, today=today)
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
            # The online MS uses a portal campus label shared with certificates.
            # Its Scheller degree page links directly to this master's GUID.
            if (
                guid == ONLINE_MANAGEMENT_GUID
                and name == "Major in Management - Online"
            ):
                display_name = name
                programme_id = "gatech-major-in-management-online-graduate-certificate-online-master"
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


def _mba_rounds(
    programme: DiscoveredProgramme, html: str, mode: str, url: str, *, today: date
) -> bool:
    """The graduate portal defers to the matching MBA route for submission rounds."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.find("h1")
    if (
        not title
        or normalise(title.get_text(" ", strip=True)) != f"{mode} MBA Admissions"
    ):
        return False
    if not soup.find("a", href=programme.application_url):
        return False
    evening = mode == "Evening"
    heading = "Evening" if evening else "Start"
    expected = [
        "Round",
        "Application Deadline",
        "Interviews",
        "Decision Notification",
        "Enrollment Fee Due" if evening else "Deposit Deadline",
    ]
    matched = {}
    seen = set()
    for table in soup.select("table"):
        header = table.find_previous("h3")
        if not header or not table.caption:
            continue
        term = re.fullmatch(
            rf"((?:Fall|Spring) 20\d{{2}}) {heading} MBA Application Deadlines",
            normalise(header.get_text(" ", strip=True)),
        )
        if not term:
            continue
        intake = term[1]
        spring = intake.startswith("Spring ")
        if spring and not evening:
            continue
        portal = [w for w in programme.windows if w.intake == intake]
        if not portal or all(w.closes_at < today.isoformat() for w in portal):
            continue
        if len(portal) != 1 or intake in seen:
            return False
        seen.add(intake)
        caption = (
            "Evening MBA Application Deadlines"
            if spring
            else "Application Deadline Dates"
            if evening
            else "MBA Application Deadline Dates"
        )
        rows = [
            [normalise(c.get_text(" ", strip=True)) for c in tr.select("th,td")]
            for tr in table.select("tr")
        ]
        if (
            normalise(table.caption.get_text(" ", strip=True)) != f"{intake} {caption}"
            or len(rows) != (3 if spring else 5)
            or rows[0] != expected
        ):
            if spring:
                continue
            return False
        rounds = []
        year = int(intake[-4:])
        years = {year - 1} if spring else {year - 1, year}
        for number, cells in enumerate(rows[1:], 1):
            if len(cells) != len(expected) or cells[0] != str(number):
                break
            try:
                day = datetime.strptime(cells[1], "%B %d, %Y").date()
            except ValueError:
                break
            if (
                day.year not in years
                or day.isoformat() > portal[0].closes_at
                or (rounds and rounds[-1].closes_at >= day.isoformat())
            ):
                break
            rounds.append(
                DiscoveredWindow(
                    round=f"Round {number}",
                    intake=intake,
                    applicant_categories=["no-f1-j1-sponsorship-required"]
                    if evening
                    else ["all"],
                    closes_at=day.isoformat(),
                    opens_at=None,
                    source_url=url,
                )
            )
        if spring:
            # Unlike Fall, a two-round Spring schedule is only corroborated
            # when its final submission date agrees exactly with the portal.
            if len(rounds) != 2 or rounds[-1].closes_at != portal[0].closes_at:
                continue
        elif len(rounds) != 4:
            return False
        matched[intake] = rounds
    if matched:
        programme.windows = [w for w in programme.windows if w.intake not in matched]
        programme.deadline_text = f"{mode} MBA Admissions. " + " ".join(
            f"{w.intake} {w.round} application deadline {w.closes_at}."
            for rounds in matched.values()
            for w in rounds
        )
    else:
        # A Spring portal observation may outlive last Fall's table. The
        # verified FAQ still applies, even before Spring rounds are posted.
        active = [w for w in programme.windows if w.closes_at >= today.isoformat()]
        if (
            not evening
            or not active
            or not all(re.fullmatch(r"Spring 20\d\d", w.intake or "") for w in active)
        ):
            return False
    if evening:
        # The FAQ covers the whole Evening MBA. Keep an unmatched live
        # portal term pending, without assigning another cohort's rounds.
        for window in programme.windows:
            if window.closes_at >= today.isoformat():
                window.applicant_categories = ["no-f1-j1-sponsorship-required"]
        programme.deadline_text += f" {EVENING_RESTRICTION} ({EVENING_FAQ})"
    for rounds in matched.values():
        programme.windows.extend(rounds)
    programme.retrieval_method = "official-graduate-admissions-json-and-scheller-html"
    return True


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
