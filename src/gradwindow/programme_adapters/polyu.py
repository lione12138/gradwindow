from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)

CATALOG_URL = "https://www.polyu.edu.hk/study/pg/taught-postgraduate"
APPLICATION_URL = "https://www38.polyu.edu.hk/eAdmission/index.do"
IGDS_APPLICATION_URL = "https://www.polyu.edu.hk/igds/application.html"
IGDS_REFERRAL = (
    "For applications and enquiries, please refer to https://www.polyu.edu.hk/igds."
)
UNIVERSITY_ID = "the-hong-kong-polytechnic-university"

CATEGORIES = {"local": "polyu-local", "non-local": "polyu-non-local"}
ROUND = r"(Early|Main|Extended) Round"
DEADLINE_RE = re.compile(
    rf"(Local|Non-Local) Application Deadline: (\d{{1,2}} [A-Za-z]{{3}} 20\d{{2}}) \({ROUND}\)",
    re.I,
)
DETAIL_DATE = re.compile(rf"{ROUND}: (20\d{{2}}-\d{{2}}-\d{{2}})", re.I)


class PolyUAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL

    def __init__(
        self,
        minimum_expected_programmes: int = 80,
        intake: str | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.requested_intake = intake

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(self.catalog_url))

        def check(course: DiscoveredProgramme) -> str | None:
            try:
                _check_detail(course, fetcher(course.source_url))
            except (FetchFailure, ValueError):
                course.windows = []
                course.parse_status = "needs-review"
                return course.id
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            failures = [key for key in pool.map(check, catalog.programmes) if key]
        if failures:
            catalog.diagnostics["detailFailedProgrammeIds"] = failures
        return catalog

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        openings = _openings(soup)
        unique = {}
        for link in soup.select('a.programme[href*="/study/pg/tpg/"]'):
            programme = self._parse_programme(link, openings)
            if programme is None:
                continue
            if programme.id in unique and unique[programme.id] != programme:
                raise ValueError(
                    f"PolyU conflicting catalogue records for {programme.id}"
                )
            unique[programme.id] = programme
        programmes = sorted(unique.values(), key=lambda item: item.id)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "PolyU catalog only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        intakes = {p.available_intakes[0] for p in programmes}
        return DiscoveredCatalog(
            application_opens_at=openings.get(intakes.pop())
            if len(intakes) == 1
            else None,
            programmes=programmes,
        )

    def _parse_programme(self, link, openings) -> DiscoveredProgramme | None:
        entry = re.fullmatch(
            r"(\d{5}) \| Sept (20\d{2}) Entry",
            _text(link.select_one(".programmes-code-and-entry-description")),
            re.I,
        )
        if not entry:
            return None
        code, year = entry.groups()
        intake = f"September {year}"
        if self.requested_intake and self.requested_intake != intake:
            return None
        href = urljoin(self.catalog_url, link["href"])
        if not re.fullmatch(
            rf"https://www\.polyu\.edu\.hk/study/pg/tpg/{year}/{code}(?:-[a-zA-Z0-9]+)*",
            href,
        ):
            return None
        title_node = link.select_one(".title")
        if title_node is None:
            return None
        title_parts = [
            _normalise_text(part)
            for part in title_node.get_text(" ", strip=True).split(" - ")
            if _normalise_text(part)
        ]
        if len(title_parts) < 2:
            return None
        subject = title_parts[0]
        degree_type = title_parts[1]
        if not _is_master_degree(degree_type, title_parts):
            return None

        section = link.select_one(".deadline-section")
        windows = _listing_windows(section, intake, openings.get(intake))
        return DiscoveredProgramme(
            id=_programme_id(subject, degree_type),
            name=_programme_name(subject, degree_type),
            degree_type=degree_type,
            faculty="",
            department="",
            source_url=href,
            application_url=self.application_url,
            available_intakes=[intake],
            windows=windows,
            deadline_text=_text(section),
            parse_status="parsed" if windows else "no-deadline",
        )


def _text(node) -> str:
    return _normalise_text(node.get_text(" ", strip=True)) if node else ""


def _openings(soup: BeautifulSoup) -> dict[str, str]:
    starts = {}
    for block in soup.select(".key-dates"):
        entry = re.fullmatch(
            r"Sept (20\d{2}) Entry", _text(block.select_one(":scope > .title")), re.I
        )
        if not entry:
            continue
        year = int(entry[1])
        intake = f"September {year}"
        for event in block.select(".event"):
            icon = event.select_one("img[alt]")
            title = _text(event.select_one(".event-title"))
            if (
                not icon
                or icon["alt"] != "Application Starts"
                or title not in {"", "Application Starts"}
            ):
                continue
            nodes = event.select("[data-start-date]")
            if len(nodes) != 1:
                starts[intake] = None
                continue
            value = nodes[0]["data-start-date"]
            try:
                day = date.fromisoformat(value)
            except ValueError:
                day = None
            if (
                day is None
                or day.isoformat() != value
                or not date(year - 1, 1, 1) <= day < date(year, 9, 1)
                or nodes[0].get("data-end-date", value) != value
                or starts.get(intake, value) != value
            ):
                starts[intake] = None
            else:
                starts[intake] = value
    return {k: v for k, v in starts.items() if v}


def _window(category, intake, opening, label, day, raw_date, excerpt, url):
    return DiscoveredWindow(
        round=label,
        applicant_categories=[CATEGORIES[category]],
        intake=intake,
        closes_at=day,
        opens_at=opening,
        opens_at_basis="official" if opening else None,
        opening_evidence=(
            f"{intake} Entry | Application Starts {opening} ({CATALOG_URL})"
            if opening
            else None
        ),
        closing_evidence=excerpt,
        deadline_evidence=DeadlineObservation("exact", excerpt, raw_date, url),
    )


def _listing_windows(section, intake, opening):
    result = {}
    if section is not None:
        for child in section.find_all(recursive=False):
            excerpt = _text(child)
            match = DEADLINE_RE.fullmatch(excerpt)
            if not match:
                continue
            category, raw_date, label = match.groups()
            category = category.lower()
            label = label.capitalize() + " round"
            try:
                day = datetime.strptime(raw_date, "%d %b %Y").date().isoformat()
            except ValueError:
                continue
            key = (category, label)
            if key in result and result[key].closes_at != day:
                return []
            result[key] = _window(
                category, intake, opening, label, day, raw_date, excerpt, CATALOG_URL
            )
    return list(result.values())


def _detail_dates(text, listed):
    # A small number of cards give only DD-Mon-YYYY in the detail table.
    # Their round name must be explicit on the matching directory entry.
    if re.fullmatch(r"\d{1,2}-[a-zA-Z]{3}-20\d{2}", text):
        day = datetime.strptime(text, "%d-%b-%Y").date().isoformat()
        if len(listed) == 1 and day == next(iter(listed.values())):
            return [(next(iter(listed)), day, text)]
        return []
    matches = list(DETAIL_DATE.finditer(text))
    if " ".join(m[0] for m in matches) != text:
        return []
    rows = [
        (m[1].capitalize() + " round", date.fromisoformat(m[2]).isoformat(), m[2])
        for m in matches
    ]
    if len({label for label, _, _ in rows}) != len(rows):
        return []
    by_round = {label: day for label, day, _ in rows}
    if not listed.items() <= by_round.items():
        return []
    ordered = [
        by_round[k]
        for k in ("Early round", "Main round", "Extended round")
        if k in by_round
    ]
    if ordered != sorted(set(ordered)):
        return []
    return rows


def _check_detail(course: DiscoveredProgramme, html: str) -> None:
    soup = BeautifulSoup(html, "html.parser")
    canonical = soup.select('link[rel="canonical"]')
    blocks = soup.select(
        "main article.node--prog-detail-tpg .prog-application-deadline"
    )
    if (
        len(canonical) != 1
        or canonical[0].get("href") != course.source_url
        or len(blocks) != 1
        or {a["href"] for a in soup.select("a[href]") if _text(a) == "Apply Now"}
        != {APPLICATION_URL}
    ):
        raise ValueError("Unconfirmed PolyU programme or application link")
    block = blocks[0]
    course.deadline_text = _text(block)
    intake = course.available_intakes[0]
    year = int(intake.split()[-1])
    windows = []
    referrals = set()
    for category, key in CATEGORIES.items():
        nodes = block.select(f":scope > .{category}")
        if len(nodes) != 1:
            continue
        title = _text(nodes[0].select_one(f":scope > .{category}"))
        deadlines = nodes[0].select(":scope > .deadline")
        if (
            not re.fullmatch(
                rf"{category} - (?:Mixed Mode|Full-time|Part-time)", title, re.I
            )
            or len(deadlines) != 1
        ):
            continue
        passage = _text(deadlines[0])
        prefix = f"Sept {year} Entry "
        if not passage.startswith(prefix):
            continue
        if passage == prefix + IGDS_REFERRAL:
            referrals.add(category)
            continue
        listing = [w for w in course.windows if w.applicant_categories == [key]]
        if not listing:
            continue
        rows = _detail_dates(
            passage[len(prefix) :], {w.round: w.closes_at for w in listing}
        )
        opening = listing[0].opens_at
        if not rows or any(
            day < (opening or f"{year - 1}-01-01") or day >= f"{year}-09-01"
            for _, day, _ in rows
        ):
            continue
        for label, day, raw_date in rows:
            windows.append(
                _window(
                    category,
                    intake,
                    opening,
                    label,
                    day,
                    raw_date,
                    f"{title} {passage}",
                    course.source_url,
                )
            )
    # The site's global Apply Now button remains on these externally handled courses.
    # Only switch the programme-wide link if both applicant categories say so.
    if referrals == set(CATEGORIES):
        course.application_url = IGDS_APPLICATION_URL
    course.parse_status = (
        "parsed" if windows else "needs-review" if course.windows else "no-deadline"
    )
    course.windows = windows


def _is_master_degree(degree_type: str, title_parts: list[str]) -> bool:
    joined = " ".join(title_parts).lower()
    if "doctor" in joined or "bachelor" in joined:
        return False
    return bool(
        re.search(
            r"\b(MSc|MA|MBA|MDes|MPhil|Master|LLM|MEd|MSocSc|MPA|MPH)\b",
            degree_type,
            flags=re.IGNORECASE,
        )
    )


def _programme_name(subject: str, degree_type: str) -> str:
    if degree_type.upper() == "MSC":
        return f"MSc in {subject}"
    if degree_type.upper() == "MA":
        return f"MA in {subject}"
    if degree_type.upper() == "MBA":
        return f"MBA in {subject}"
    if degree_type.lower() == "master":
        return f"Master of {subject}"
    return f"{degree_type} in {subject}"


def _programme_id(subject: str, degree_type: str) -> str:
    return f"polyu-{_slug(subject)}-{_slug(degree_type)}"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _normalise_text(value: str) -> str:
    return " ".join(value.replace("\u00a0", " ").split())
