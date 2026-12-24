from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .berkeley_additional import ADDITIONAL_URLS, enrich_additional
from .berkeley_business import BUSINESS_URLS, enrich_business
from .berkeley_dates import (
    _FULL_DATE_FORMAT,
    GRAD_APPLY,
    GRAD_REQUIREMENTS,
    _division_opening,
    _one_match,
    _parse_date,
    _set_exact,
)
from .berkeley_internal import WATCH_URLS, enrich_internal, enrich_mph

UNIVERSITY_ID = "university-of-california-berkeley-ucb"
CATALOG_URL = "https://grad.berkeley.edu/admissions/our-programs/"
MDES_URL = "https://design.berkeley.edu/admissions/apply"
EXISTING_EECS_MENG_ID = "berkeley-eecs-meng"
EECS_MENG_APPLICATION_URL = (
    "https://eecs.berkeley.edu/academics/graduate/industry-programs/meng/"
)

_FLYOUT_ID_RE = re.compile(r"^flyout_(?P<id>\d+)$")
CED_URL = "https://ced.berkeley.edu/admissions/graduate-admissions"
MFE_URL = "https://mfe.haas.berkeley.edu/admissions"
MFE_FAQ = MFE_URL + "/faq"
MFE_FLEX_RESTRICTION = (
    "Since the two-year Berkeley MFE Flex is a part-time online program, "
    "we are unable to assist with or issue an F-1 student visa."
)
MBA_URL = "https://mba.haas.berkeley.edu/admissions"
MBA_CYCLE_URL = MBA_URL + "/uc-advantage"
MBA_JOINT_URL = MBA_URL + "/concurrent-degree-applicants"
HAAS_APPLY = "https://applynow.haas.berkeley.edu/apply/"
PDP_URL = "https://cbepdp.berkeley.edu/how-to-apply"
PDP_OVERVIEW = "https://cbepdp.berkeley.edu/"
MPA_URL = (
    "https://gspp.berkeley.edu/programs/masters-of-public-affairs-mpa/apply-for-the-mpa"
)

# Each entry is a separate programme's admissions source and its intake,
# application deadline and (where published on the same page) opening labels.
# A missing opening pattern requires positive Graduate Division route evidence.
_FALL_SCHEDULES = {
    "statistics-and-data-science-ma": (
        "https://statistics.berkeley.edu/academics/masters",
        r"Applications for Fall (20\d{2}) Are Open",
        r"Application Deadline: (\d{2}/\d{2}/20\d{2})",
        r"F{yy} Applications Open: (DATE)",
        "Application deadline",
    ),
    "master-of-artificial-intelligence-and-machine-learning-maiml": (
        "https://cdss.berkeley.edu/academics/graduate-education/master-artificial-intelligence-and-machine-learning",
        r"Fall (20\d{2}) Applications Open",
        r"Application Deadline: (DATE)",
        r"Fall {year} Applications Open (DATE)",
        "Application deadline",
    ),
    "master-of-climate-solutions-mcs": (
        "https://climatesolutions.berkeley.edu/mcs/admissions-overview-2/",
        r"Graduate Division website for the Fall (20\d{2}) term",
        r"Standard Application Application deadline: \w+, (DATE)",
        r"Applications for MCS open (DATE)",
        "Standard application",
    ),
    "development-engineering-mdeveng": (
        "https://developmentengineering.berkeley.edu/apply/",
        r"MDevEng Fall (20\d{2}) Admissions Timeline",
        r"Final Application Deadline \w+, (DATE)",
        r"Admissions Timeline Application Opens (DATE)",
        "Final deadline",
    ),
    "bioengineering-meng": (
        "https://bioeng.berkeley.edu/meng/application-instructions",
        r"Applications for Fall (20\d{2}) are due",
        r"Applications for Fall 20\d{2} are due (DATE)",
        None,
        "Application deadline",
    ),
    "master-of-analytics-manlytx": (
        "https://analytics.berkeley.edu/how-to-apply/",
        r"Applications for Fall (20\d{2}) admissions to the Master of Analytics",
        r"Final Deadline: \w+, (DATE)",
        None,
        "Final deadline",
    ),
    "industrial-engineering-and-operations-research-meng": (
        "https://ieor.berkeley.edu/academics/master-of-engineering/how-to-apply/",
        r"Applications for Fall (20\d{2}) admissions to the IEOR MEng",
        r"Final Deadline: \w+, (DATE)",
        None,
        "Final deadline",
    ),
    "eecs-electrical-engineering-and-computer-sciences-meng": (
        EECS_MENG_APPLICATION_URL,
        r"Fall (20\d{2}) Graduate Admission application for EECS",
        r"deadline to apply for the MEng program is \w+, (DATE)",
        None,
        "Application deadline",
    ),
    "mechanical-engineering-meng": (
        "https://me.berkeley.edu/graduate/meng-admissions/",
        r"Fall (20\d{2}) Admissions Cycle",
        r"Online Application Application Deadline: \w+, (DATE)",
        None,
        "Application deadline",
    ),
    "information-management-and-systems-mims": (
        "https://www.ischool.berkeley.edu/programs/mims/admissions",
        r"MIMS Admissions Next start date: August (20\d{2})",
        r"Next start date: August 20\d{2} Application deadline: (DATE)",
        None,
        "Application deadline",
    ),
    "journalism-mj": (
        "https://journalism.berkeley.edu/admissions/",
        r"Final deadline for Fall (20\d{2}): Apply by",
        r"Final Deadline: (DATE) at [^:]{1,3}:\d{2} pm PT Master of Journalism",
        None,
        "Final deadline",
    ),
    "development-practice-mdp": (
        "https://gspp.berkeley.edu/programs/master-of-development-practice-mdp/applying-for-the-mdp",
        r"final application deadline for the Fall (20\d{2}) admissions cycle",
        r"final application deadline for the Fall {year} admissions cycle is (DATE)",
        r"The Fall {year} application will open on (DATE)",
        "Final deadline",
    ),
}

_CED_DEGREES = {
    "architecture-march": "Master of Architecture (MArch)",
    "architecture-ms": "Master of Science in Architecture (MS)",
    "landscape-architecture-mla": "Master of Landscape Architecture (MLA)",
    "landscape-architecture-architecture-mla-march": "Master of Architecture/Master of Landscape Architecture (MArch/MLA)",
}
_MFE_FLEX = "master-of-financial-engineering-mfe-2-year-part-time"
_MFE_SLUGS = {"master-of-financial-engineering-mfe", _MFE_FLEX}


class BerkeleyAdapter(BaseProgrammeAdapter):
    """Discover Berkeley master's programmes and official closing dates."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = "https://grad.berkeley.edu/admissions/application-process/"
    intake = "Varies by programme"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (
        GRAD_APPLY,
        *ADDITIONAL_URLS,
        *BUSINESS_URLS,
        *WATCH_URLS,
        MDES_URL,
        GRAD_REQUIREMENTS,
        CED_URL,
        MFE_URL,
        MFE_FAQ,
        MBA_URL,
        MBA_CYCLE_URL,
        MBA_JOINT_URL,
        PDP_URL,
        PDP_OVERVIEW,
        MPA_URL,
        *(rule[0] for rule in _FALL_SCHEDULES.values()),
    )

    def __init__(self, minimum_expected_programmes: int = 105) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = super().parse_catalog_from_fetcher(fetcher)
        _enrich_programmes(catalog, fetcher)
        for programme in catalog.programmes:
            if (
                programme.source_url != "https://grad.berkeley.edu/program/design-mdes/"
                or programme.degree_type != "MDes"
                or len(programme.windows) != 1
                or programme.windows[0].intake != "Fall admission"
            ):
                continue
            try:
                detail = fetcher(MDES_URL)
            except Exception as exc:
                reason = f"MDes admissions page unavailable: {type(exc).__name__}"
            else:
                if _apply_mdes_dates(programme, detail):
                    continue
                reason = "MDes dates missing, ambiguous or inconsistent with directory."
            catalog.warnings.append({"sourceUrl": MDES_URL, "reason": reason})
        return catalog

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        programmes = [_programme(record) for record in _catalogue_records(html)]
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "Berkeley's official directory only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _enrich_programmes(catalog: DiscoveredCatalog, fetcher: Fetcher) -> None:
    pages = {}

    def read(url):
        if url not in pages:
            try:
                soup = BeautifulSoup(fetcher(url), "html.parser")
                body = soup.select_one("main") or soup.select_one("#content") or soup
                pages[url] = (
                    _normalise(body.get_text(" ", strip=True)),
                    {
                        link["href"].split("?")[0]
                        for link in body.select("a[href]")
                        if link["href"].split("?")[0]
                        != "https://grad.berkeley.edu/admissions/"
                        or _normalise(link.get_text(" ", strip=True)).casefold()
                        == "online application"
                    },
                )
            except Exception as exc:
                catalog.warnings.append(
                    {"sourceUrl": url, "reason": type(exc).__name__}
                )
                pages[url] = ("", set())
        return pages[url]

    for programme in catalog.programmes:
        if len(programme.windows) != 1:
            continue
        slug = urlparse(programme.source_url).path.rstrip("/").split("/")[-1]
        if (
            enrich_business(programme, slug, read)
            or enrich_additional(programme, slug, read)
            or enrich_internal(programme, slug, read)
            or enrich_mph(programme, slug, read)
        ):
            continue
        window = programme.windows[0]
        if window.intake == "Fall admission":
            if slug in _FALL_SCHEDULES:
                _apply_fall_schedule(programme, _FALL_SCHEDULES[slug], read)
            elif slug in _CED_DEGREES:
                _apply_ced_schedule(programme, _CED_DEGREES[slug], read)
            elif slug.startswith("business-administration-"):
                _apply_haas_schedule(programme, slug, read)
            elif slug == "chemical-and-biomolecular-engineering-prof-ms-pdp":
                _apply_pdp_schedule(programme, read)
        elif window.intake == "Summer admission" and slug == "public-affairs-mpa":
            _apply_mpa_schedule(programme, read(MPA_URL)[0])
        elif window.intake == "Spring admission" and slug in _MFE_SLUGS:
            _apply_mfe_schedule(programme, read, flex=slug == _MFE_FLEX)


def _apply_fall_schedule(programme, rule, read):
    url, cycle_pattern, deadline_pattern, opening_pattern, label = rule
    text, links = read(url)
    cycle = _one_match(cycle_pattern, text)
    if not cycle:
        return
    end = _one_match(deadline_pattern.replace("{year}", cycle[1]), text)
    if not end:
        return
    if opening_pattern:
        start = _one_match(
            opening_pattern.replace("{year}", cycle[1]).replace("{yy}", cycle[1][-2:]),
            text,
        )
        if not start:
            return
        opening, source = start[1], url
    else:
        # Never apply a central date to a programme using its own portal.
        if not links.intersection(
            {
                GRAD_APPLY,
                "https://grad.berkeley.edu/admissions/steps-to-apply/apply/",
                "https://grad.berkeley.edu/admissions/",
            }
        ):
            return
        start = _division_opening(read)
        if not start or start[1] != cycle[1]:
            return
        opening, source = start[2], GRAD_REQUIREMENTS
    _set_exact(
        programme,
        cycle[1],
        _parse_date(opening),
        _parse_date(end[1]),
        url,
        label,
        f"{start[0]} ({source}). {cycle[0]} … {end[0]} ({url}).",
    )


def _apply_ced_schedule(programme, degree, read):
    text, _ = read(CED_URL)
    if (
        "following fall term only" not in text
        or "submit your application through UC Berkeley’s Graduate Division" not in text
    ):
        return
    opening = _division_opening(read)
    entries = [
        match
        for match in re.finditer(
            r"Deadline: ([A-Za-z]+ \d{1,2}, 20\d{2}) (.{1,320}?)(?=Deadline:|Explore Bauer|Concurrent Degrees|$)",
            text,
        )
        if degree in match[2]
    ]
    if not opening or len(entries) != 1:
        return
    deadline = entries[0][1]
    _set_exact(
        programme,
        opening[1],
        _parse_date(opening[2]),
        _parse_date(deadline),
        CED_URL,
        "Application deadline",
        f"{opening[0]} ({GRAD_REQUIREMENTS}). CED Graduate Division applications for the "
        f"following fall term only. Deadline: {deadline} … {degree} ({CED_URL}).",
    )


def _apply_pdp_schedule(programme, read):
    text, _ = read(PDP_URL)
    cycle = _one_match(r"Fall (20\d{2}) Cohort", read(PDP_OVERVIEW)[0])
    end = _one_match(r"Final Deadline: (DATE)", text)
    opening = _division_opening(read)
    if (
        not cycle
        or not end
        or not opening
        or opening[1] != cycle[1]
        or "Visit the UC Berkeley Graduate Admissions portal" not in text
        or "Chemical and Biomolecular Engineering Prof MS" not in text
    ):
        return
    _set_exact(
        programme,
        cycle[1],
        _parse_date(opening[2]),
        _parse_date(end[1]),
        PDP_URL,
        "Final deadline",
        f"{cycle[0]} ({PDP_OVERVIEW}). {opening[0]} ({GRAD_REQUIREMENTS}). {end[0]} ({PDP_URL}).",
    )


def _apply_mpa_schedule(programme, text):
    # Only the final round excludes applicants needing F-1/J-1 visas.
    dates = _one_match(
        r"cohort beginning May (20\d{2}) will be available on "
        r"([A-Za-z]+ \d{1,2})(?:st|nd|rd|th)?, (20\d{2})\. Applications are "
        r"submitted through the Graduate Division using the Summer \1 Application",
        text,
    )
    rounds = _one_match(
        r"Round: Online Application submitted by: Decision Released: One (DATE) "
        r"\(Best option for International applicants given visa processing times\) "
        r"Late January Two (DATE) Early-March Final (DATE) Mid-March",
        text,
    )
    restriction = "International applicants requiring F-1 or J-1 visas must apply by either the Round One or Round Two deadlines"
    if not dates or not rounds or restriction not in text:
        return
    start = _parse_date(f"{dates[2]}, {dates[3]}")
    first, second, final = map(_parse_date, rounds.groups())
    if (
        not start
        or not first
        or not second
        or not final
        or not start < first < second < final
        or first.year != start.year
        or start.year != int(dates[1]) - 1
        or second.year != int(dates[1])
        or final.year != second.year
        or final.isoformat() != programme.windows[0].closes_at
    ):
        return
    programme.windows = [
        DiscoveredWindow(
            round=label,
            intake=f"Summer {dates[1]}",
            applicant_categories=categories,
            opens_at=start.isoformat(),
            opens_at_basis="official",
            closes_at=closing.isoformat(),
            source_url=MPA_URL,
        )
        for label, closing, categories in (
            ("Round 1", first, ["all"]),
            ("Round 2", second, ["all"]),
            ("Final deadline", final, ["no-f1-j1-visa-required"]),
        )
    ]
    programme.deadline_text = f"{dates[0]}. {rounds[0]} {restriction}. ({MPA_URL})."
    programme.application_url = GRAD_APPLY
    programme.parse_status = "parsed"


def _apply_haas_schedule(programme, slug, read):
    """Require the enrollment year, round schedule and degree-specific route."""
    mba = slug == "business-administration-mba"
    engineering = slug.startswith("business-administration-") and slug.endswith(
        "-mba-meng"
    )
    other = {
        "business-administration-climate-solutions-mba-mcs": "MBA/MCS",
        "business-administration-health-policy-and-management-mba-mph": "MBA/MPH",
    }.get(slug)
    if not (mba or engineering or other):
        return
    text, _ = read(MBA_URL)
    scope, links = read(MBA_CYCLE_URL)
    cycle = _one_match(r"Full-time MBA Program for Fall (20\d{2}) enrollment", scope)
    if (
        not cycle
        or MBA_URL not in links
        or "There are three Application Deadlines" not in scope
    ):
        return
    year = int(cycle[1])
    if f"{year - 1}-{year} Application Deadlines" not in text:
        return
    if not mba:
        joint, _ = read(MBA_JOINT_URL)
        degree = "MBA/MEng" if engineering else other
        if (
            f"{degree} program applicants must complete the MBA application form"
            not in joint
        ):
            return
        if engineering and "must apply in Round 1 or Round 2" not in joint:
            return
    _apply_numbered_deadlines(
        programme,
        text.replace(" ,", ","),
        f"Fall {year}",
        MBA_URL,
        3,
        2 if engineering else 3,
        year,
    )


def _apply_mfe_schedule(programme, read, *, flex):
    text, _ = read(MFE_URL)
    cycle = _one_match(r"Spring (20\d{2}) Application Round 1 Deadline", text)
    if (
        not cycle
        or "Both programs start in the spring" not in text
        or "one-year full-time program and a two-year Flex option" not in text
    ):
        return
    if flex:
        faq, _ = read(MFE_FAQ)
        if (
            "The application deadlines are the same as for the full-time option."
            not in faq
            or MFE_FLEX_RESTRICTION not in faq
        ):
            return
    _apply_numbered_deadlines(
        programme,
        text,
        f"Spring {cycle[1]}",
        MFE_URL,
        4,
        4,
        int(cycle[1]) - 1,
        category="no-f1-sponsorship-required" if flex else "all",
    )
    if flex and len(programme.windows) == 4:
        programme.deadline_text += f" {MFE_FLEX_RESTRICTION} ({MFE_FAQ})"


def _apply_numbered_deadlines(
    programme,
    text,
    intake,
    url,
    expected_count,
    last_round,
    deadline_year,
    *,
    category="all",
):
    rounds = re.findall(r"Round (\d+) Deadline: ([A-Za-z]+ \d{1,2}, 20\d{2})", text)
    if [int(n) for n, _ in rounds] != list(range(1, expected_count + 1)):
        return
    dates = [_parse_date(day) for _, day in rounds]
    if (
        not all(dates)
        or sorted(set(dates)) != dates
        or dates[last_round - 1].isoformat() != programme.windows[0].closes_at
        or dates[0].year != deadline_year - 1
        or any(day.year != deadline_year for day in dates[1:])
    ):
        return
    programme.windows = [
        DiscoveredWindow(
            round=f"Round {n}",
            closes_at=day.isoformat(),
            applicant_categories=[category],
            opens_at=None,
            intake=intake,
            source_url=url,
        )
        for n, day in enumerate(dates[:last_round], 1)
    ]
    programme.deadline_text = f"{intake} Application. " + "; ".join(
        f"Round {n} Deadline: {day}" for n, day in rounds[:last_round]
    )
    programme.application_url = HAAS_APPLY


def _apply_mdes_dates(programme: DiscoveredProgramme, html: str) -> bool:
    """Only use the programme's own dates for the same fall intake and deadline."""
    soup = BeautifulSoup(html, "html.parser")
    if not soup.title or "Berkeley MDes" not in soup.title.get_text():
        return False
    schedules = soup.select("h2 + p + ul")
    schedules = [
        schedule
        for schedule in schedules
        if schedule.find_previous("h2").get_text(strip=True)
        == "Key Dates for Next Admissions Cycle"
    ]
    if len(schedules) != 1:
        return False
    schedule = schedules[0]
    scope = _normalise(schedule.find_previous_sibling("p").get_text(" ", strip=True))
    cycle = re.search(r"starting the program in (Fall (20\d{2})):$", scope)
    lines = [
        _normalise(li.get_text(" ", strip=True))
        for li in schedule.find_all("li", recursive=False)
    ]
    if not cycle or len(lines) < 2:
        return False
    dates = []
    for line, action in zip(lines[:2], ("opens", "closes"), strict=True):
        match = re.fullmatch(
            r"([A-Za-z]+ \d{1,2}, 20\d{2})(?: at|,) "
            rf"\d{{1,2}}:\d{{2}}\s*[ap]m P[SD]?T: Application {action}",
            line,
            re.I,
        )
        if not match:
            return False
        try:
            dates.append(datetime.strptime(match.group(1), _FULL_DATE_FORMAT).date())
        except ValueError:
            return False
    opening, closing = dates
    window = programme.windows[0]
    if (
        closing.isoformat() != window.closes_at
        or closing.year != int(cycle[2])
        or opening.year != closing.year - 1
    ):
        return False
    window.intake = cycle[1]
    window.opens_at = opening.isoformat()
    window.opens_at_basis = "official"
    window.source_url = MDES_URL
    programme.application_url = "https://gradapp.berkeley.edu/apply/"
    programme.deadline_text = f"{cycle[1]}: {lines[0]}. {lines[1]}."
    programme.parse_status = "parsed"
    return True


def _catalogue_records(html: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    records = []
    seen_ids = set()
    for flyout in soup.select('div.flyout[id^="flyout_"]'):
        flyout_match = _FLYOUT_ID_RE.fullmatch(str(flyout.get("id", "")))
        title_node = flyout.select_one(".flyout__header__text--title h2")
        source_link = flyout.select_one(".flyout__header__text--url a[href]")
        details_table = flyout.select_one(".flyout__body__details--table")
        if (
            flyout_match is None
            or title_node is None
            or source_link is None
            or details_table is None
        ):
            continue
        details = _detail_values(details_table)
        if "Masters / Professional" not in details.get("Degrees Awarded", ""):
            continue
        catalogue_id = flyout_match.group("id")
        source_url = str(source_link.get("href", ""))
        if catalogue_id in seen_ids or not _is_official_url(source_url):
            continue
        website_link = flyout.select_one(".flyout__body__website a[href]")
        website_url = (
            str(website_link.get("href", "")) if website_link is not None else ""
        )
        department = details.get("Departments", "")
        if not department:
            department_node = flyout.select_one(".flyout__header__text--department")
            if department_node is not None:
                department = _normalise(department_node.get_text(" ", strip=True))
        records.append(
            {
                "catalogueId": catalogue_id,
                "name": _normalise(title_node.get_text(" ", strip=True)),
                "department": department or "University of California, Berkeley",
                "deadline": details.get("Application Deadline", "Unavailable"),
                "admitTerms": details.get("Admit Terms", "Varies by programme"),
                "degreeTypes": details.get("Degree Types", "Master"),
                "sourceUrl": source_url,
                "websiteUrl": website_url
                if _is_official_url(website_url)
                else source_url,
            }
        )
        seen_ids.add(catalogue_id)
    if not records:
        raise ValueError("Berkeley directory did not contain its master's programmes")
    return records


def _detail_values(table) -> dict[str, str]:
    values = {}
    for row in table.find_all("div", recursive=False):
        cells = row.find_all("div", recursive=False)
        if len(cells) < 2:
            continue
        key = _normalise(cells[0].get_text(" ", strip=True))
        value = _normalise(cells[1].get_text(" ", strip=True))
        if key:
            values[key] = value
    return values


def _programme(record: dict[str, str]) -> DiscoveredProgramme:
    source_url = record["sourceUrl"]
    slug = urlparse(source_url).path.rstrip("/").split("/")[-1]
    programme_id = f"berkeley-{record['catalogueId']}-{slug}"
    application_url = record["websiteUrl"]
    if slug == "electrical-engineering-computer-sciences-meng":
        programme_id = EXISTING_EECS_MENG_ID
        application_url = EECS_MENG_APPLICATION_URL
    windows = _deadline_windows(record)
    deadline = record["deadline"]
    if windows:
        deadline_text = (
            f"Berkeley's official Graduate Division directory lists {deadline} "
            f"for {record['admitTerms']} admission. The directory does not establish "
            "an exact application opening date for this programme. No opening date "
            "is inferred."
        )
    else:
        deadline_text = (
            "Berkeley's official Graduate Division directory lists the application "
            f"deadline as {deadline!r} for {record['admitTerms']} admission. No "
            "exact opening and closing pair is available from the directory, so the "
            "programme remains monitored and no dates are inferred."
        )
    return DiscoveredProgramme(
        id=programme_id,
        name=record["name"],
        degree_type=_degree_type(record["degreeTypes"]),
        faculty=record["department"],
        department=record["department"],
        source_url=source_url,
        application_url=application_url,
        windows=windows,
        deadline_text=deadline_text,
        parse_status="incomplete" if windows else "no-deadline",
        retrieval_method="official-graduate-program-directory",
        evidence_quality="official-full-text",
    )


def _deadline_windows(record: dict[str, str]) -> list[DiscoveredWindow]:
    try:
        closes_at = datetime.strptime(record["deadline"], _FULL_DATE_FORMAT).date()
    except ValueError:
        return []
    admit_terms = record["admitTerms"]
    intake = f"{admit_terms} admission"
    return [
        DiscoveredWindow(
            round="Application deadline",
            opens_at=None,
            closes_at=closes_at.isoformat(),
            intake=intake,
            source_url=record["sourceUrl"],
        )
    ]


def _degree_type(value: str) -> str:
    compact = value.replace(".", "").replace(",", "/")
    compact = re.sub(r"\s+", "", compact)
    compact = re.sub(r"/{2,}", "/", compact).strip("/")
    return compact or "Master"


def _is_official_url(value: str) -> bool:
    # Some directory links concatenate two different programme URLs in one
    # href. Keep the verified programme page when the target is ambiguous.
    if re.search(r"\s", value) or value.count("://") != 1:
        return False
    parsed = urlparse(value)
    hostname = parsed.hostname or ""
    return parsed.scheme in {"http", "https"} and (
        hostname == "berkeley.edu" or hostname.endswith(".berkeley.edu")
    )


def _normalise(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("\u200b", "")).strip()
