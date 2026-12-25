from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
    InconsistentCatalogueError,
)

HOME_URL = "https://www.gs.cuhk.edu.hk/"
DIRECTORY_URL = urljoin(HOME_URL, "programmes")
CATALOG_URL = "https://www.gs.cuhk.edu.hk/admissions/application-deadline"
APPLICATION_URL = "https://www.gradsch.cuhk.edu.hk/OnlineApp/login_email.aspx"
UNIVERSITY_ID = "the-chinese-university-of-hong-kong"

# Course-level announcements take precedence over the central opening.
# A month or a planned launch is not evidence for an exact date.
OPENING_EXCEPTIONS = {
    (
        "2027/28",
        "cuhk-laws-in-global-practice-executive-master",
    ): "https://www.law.cuhk.edu.hk/app/study-with-us/llm-exec/",
    (
        "2027/28",
        "cuhk-science-in-digital-economy-and-artificial-intelligence-master",
    ): "https://www.econ.cuhk.edu.hk/dept/deai",
    (
        "2027/28",
        "cuhk-science-in-pharmaceutical-sciences-and-drug-development-master",
    ): "https://www.pharmacy.cuhk.edu.hk/1/education/tpg/mscpsdd/",
    (
        "2027/28",
        "cuhk-smart-governance-and-city-operation-msc",
    ): "https://mssgco.grm.cuhk.edu.hk/",
    (
        "2027/28",
        "cuhk-ai-humanities-ma",
    ): "https://www.arts.cuhk.edu.hk/web/news/work-with-ai-imagine-beyond-ai-introducing-cuhks-ma-in-ai-humanities",
    (
        "2027/28",
        "cuhk-medical-laboratory-sciences-msc",
    ): "https://www.cuhk.edu.hk/med/acp/mls/applying.html",
    (
        "2027/28",
        "cuhk-artificial-intelligence-and-communication-msc",
    ): "https://www.com.cuhk.edu.hk/events/information-session-for-taught-postgraduate-programmes-of-school-of-journalism-and-communication-cuhk-oct-10/",
}

MONTHS = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?"
)
DATE_RE = re.compile(
    rf"\b(?P<date>\d{{1,2}}\s+(?:{MONTHS})\s+20\d{{2}})\b",
    flags=re.IGNORECASE,
)
OPEN_DATE_RE = re.compile(
    rf"Application Commencement Date[^:]*:\s*(?P<date>\d{{1,2}}\s+"
    rf"(?:{MONTHS})\s+20\d{{2}})",
    flags=re.IGNORECASE,
)
INTAKE_RE = re.compile(
    r"Applications for (?:admission to the University['’]s postgraduate programmes for )?"
    r"the (?P<intake>[A-Za-z]+ 20\d{2}|20\d{2}/(?:20)?\d{2}) intake\b",
    re.I,
)
ANNOUNCEMENT_RE = re.compile(
    INTAKE_RE.pattern + r" will open from " + DATE_RE.pattern, re.I
)


class CUHKAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (CATALOG_URL, HOME_URL)

    def __init__(self, minimum_expected_programmes: int = 100) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        html = fetcher(self.catalog_url)
        return self.parse_catalog(html, fetcher=fetcher)

    def parse_catalog(
        self, html: str, *, fetcher: Fetcher | None = None
    ) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        page_text = " ".join(soup.get_text(" ", strip=True).split())
        open_match = OPEN_DATE_RE.search(page_text)
        if open_match is None:
            raise ValueError("CUHK application commencement date was not found")
        opens_at = _parse_date(open_match.group("date"))

        programmes: list[DiscoveredProgramme] = []
        for group in soup.select(".view-grouping"):
            faculty_node = group.select_one(":scope > .view-grouping-header")
            if faculty_node is None:
                continue
            faculty = _normalise_text(faculty_node.get_text(" ", strip=True))
            for division in group.select(".collapse-item"):
                department_node = division.select_one(
                    ":scope > .collapse-item-header span"
                )
                if department_node is None:
                    continue
                department = _normalise_text(department_node.get_text(" ", strip=True))
                content = division.select_one(":scope > .collapse-item-content")
                if content is None:
                    continue
                programmes.extend(self._parse_department(content, faculty, department))

        unique = {item.id: item for item in programmes}
        programmes = sorted(unique.values(), key=lambda item: item.id)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "CUHK catalog only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        deadlines = [
            window.closes_at for programme in programmes for window in programme.windows
        ]
        warnings = []
        if deadlines and max(deadlines) < opens_at:
            latest_deadline = max(deadlines)
            warnings.append(
                {
                    "reason": "SOURCE_CYCLE_TRANSITION",
                    "message": (
                        f"CUHK has published a {opens_at} application commencement "
                        "date, but the latest programme deadline still belongs to "
                        f"the previous cycle ({latest_deadline})."
                    ),
                    "sourceUrl": self.catalog_url,
                    "applicationOpensAt": opens_at,
                    "latestPublishedDeadline": latest_deadline,
                }
            )
        catalog = DiscoveredCatalog(
            application_opens_at=opens_at,
            programmes=programmes,
            warnings=warnings,
        )
        if warnings:
            # The new statement cannot substantiate the preceding deadlines.
            for programme in programmes:
                programme.windows.clear()
                programme.parse_status = "needs-review"
            return catalog

        # An older, self-contained bulletin may name the intake explicitly.
        # Navigation labels such as "Admissions Events" never prove the cycle.
        inline = INTAKE_RE.search(page_text)
        if inline and not soup.select_one('a[href="/programmes"]'):
            intake = _intake_label(inline["intake"])
            for programme in programmes:
                if _conflicting_rounds(programme.windows):
                    programme.windows.clear()
                    programme.parse_status = "needs-review"
                for window in programme.windows:
                    window.intake = intake
                    window.opening_evidence = f"{inline[0]}. {open_match[0]}."
            return catalog

        if not fetcher:
            raise ValueError("CUHK intake requires the Graduate School announcement")
        self._verify_catalog(catalog, soup, fetcher)
        return catalog

    def _verify_catalog(
        self, catalog: DiscoveredCatalog, soup: BeautifulSoup, fetcher: Fetcher
    ) -> None:
        announcements = {
            (m["intake"], m["date"]): m
            for m in ANNOUNCEMENT_RE.finditer(_page_text(fetcher(HOME_URL)))
        }
        announcement = next(iter(announcements.values()), None)
        if (
            announcement is None
            or len(announcements) != 1
            or _parse_date(announcement["date"]) != catalog.application_opens_at
        ):
            raise InconsistentCatalogueError(
                "CUHK intake announcement and commencement date disagree",
                [HOME_URL, CATALOG_URL],
            )
        intake = _intake_label(announcement["intake"])
        if not soup.find("a", href=self.application_url):
            raise ValueError("CUHK application portal could not be verified")
        portals = _separate_portals(fetcher(self.application_url))
        pages = _programme_links(fetcher)
        # Only individually verified regular routes inherit the commencement.
        opens_at = catalog.application_opens_at
        catalog.application_opens_at = None

        def verify(programme: DiscoveredProgramme) -> str | None:
            urls = pages[programme.id]
            if len(urls) != 1:
                return "missing or ambiguous programme link"
            url = next(iter(urls))
            programme.source_url = url
            portal = portals.get(_portal_name(programme.name))
            if portal is not None:
                if not _cuhk_https(portal):
                    return "separate external application portal"
                programme.application_url = portal
            elif programme.faculty == "Faculty of Business Administration":
                return "business application portal not confirmed"
            if not programme.windows:
                return None
            try:
                windows = _detail_windows(fetcher(url), programme)
            except (FetchFailure, ValueError) as exc:
                return str(exc)
            programme.windows = windows
            programme.evidence_quality = "official-full-text"
            programme.retrieval_method = "programme-detail"
            for window in windows:
                window.intake = intake
                if (intake, programme.id) == (
                    "2027/28",
                    "cuhk-medical-laboratory-sciences-msc",
                ):
                    window.applicant_categories = ["cuhk-hk-resident"]
                if (
                    not portal
                    and (intake, programme.id) not in OPENING_EXCEPTIONS
                    and opens_at
                    and window.closes_at >= opens_at
                    and not window.round.startswith("Early round")
                ):
                    window.opens_at = opens_at
                    window.opens_at_basis = "official"
                    window.opening_evidence = f"{announcement[0]}. {HOME_URL}"
            return None

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(verify, catalog.programmes))
        failures = {}
        for programme, reason in zip(catalog.programmes, results, strict=True):
            if reason:
                programme.windows.clear()
                programme.parse_status = "needs-review"
                failures[programme.id] = reason
        catalog.diagnostics.update(
            verifiedIntake=intake,
            programmeOpeningReview={
                p.id: OPENING_EXCEPTIONS[intake, p.id]
                for p in catalog.programmes
                if (intake, p.id) in OPENING_EXCEPTIONS
            },
            detailFailedProgrammeIds=sorted(failures),
            detailReviewReasons=failures,
        )
        if not any(p.windows for p in catalog.programmes):
            raise InconsistentCatalogueError(
                "CUHK programme deadlines could not be confirmed",
                [CATALOG_URL, DIRECTORY_URL],
            )

    def _parse_department(
        self,
        content,
        faculty: str,
        department: str,
    ) -> list[DiscoveredProgramme]:
        programmes: list[DiscoveredProgramme] = []
        for column in content.select(":scope > .col-12"):
            heading = column.find(["h2", "h3"], recursive=False)
            if heading is None or "Taught Programmes" not in heading.get_text(
                " ", strip=True
            ):
                continue
            for box in column.select(":scope > .MAinAnthropology"):
                title_node = box.select_one(":scope > .title-bg")
                deadline_node = box.select_one(":scope > .content-bg")
                if title_node is None or deadline_node is None:
                    continue
                title = _normalise_text(title_node.get_text(" ", strip=True))
                degree_type = _degree_type(title)
                if degree_type is None:
                    continue
                windows = _parse_windows(deadline_node)
                programmes.append(
                    DiscoveredProgramme(
                        id=_programme_id(title),
                        name=title,
                        degree_type=degree_type,
                        faculty=faculty,
                        department=department,
                        source_url=self.catalog_url,
                        application_url=self.application_url,
                        windows=windows,
                        deadline_text=_normalise_text(
                            deadline_node.get_text(" ", strip=True)
                        ),
                        parse_status="parsed" if windows else "no-deadline",
                    )
                )
        return programmes


def _page_text(html: str) -> str:
    return _normalise_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))


def _intake_label(value: str) -> str:
    if "/" in value:
        first, last = value.split("/")
        if last not in {str(int(first) + 1), str(int(first) + 1)[-2:]}:
            raise ValueError("Invalid CUHK academic year")
        return f"{first}/{last[-2:]}"
    return datetime.strptime(value, "%B %Y").strftime("%B %Y")


def _cuhk_https(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.netloc.endswith(".cuhk.edu.hk")


def _portal_name(title: str) -> str:
    return (
        title.casefold()
        .replace("executive mba", "emba")
        .replace("executive master of professional accountancy", "empacc")
        .replace("master of science in ", "msc in ")
    )


def _separate_portals(html: str) -> dict[str, str]:
    page = BeautifulSoup(html, "html.parser")
    if (
        "following programmes have different websites"
        not in _normalise_text(page.get_text(" ", strip=True)).lower()
    ):
        raise ValueError("CUHK separate application routes could not be checked")
    routes = {}
    for link in page.select("a[href]"):
        name = _portal_name(_normalise_text(link.get_text(" ", strip=True)))
        if name:
            routes[name] = urljoin(APPLICATION_URL, link["href"])
    return routes


def _programme_links(fetcher: Fetcher) -> dict[str, set[str]]:
    pages = defaultdict(set)
    directory = BeautifulSoup(fetcher(DIRECTORY_URL), "html.parser")
    faculties = {
        link["href"]
        for link in directory.select("a[href]")
        if re.fullmatch(r"/programmes/(?!study-options)[a-z-]+", link["href"])
    }
    for path in sorted(faculties):
        faculty = BeautifulSoup(fetcher(urljoin(HOME_URL, path)), "html.parser")
        for link in faculty.select(".TaughtProgrammes a[href]"):
            href = link["href"]
            if not re.fullmatch(r"/programmes/[a-z-]+/[a-z0-9-]+", href):
                continue
            title = _normalise_text(link.get_text(" ", strip=True))
            pages[_programme_id(title)].add(urljoin(HOME_URL, href))
    return pages


def _identity(w: DiscoveredWindow) -> tuple[str, tuple[str, ...]]:
    return w.round, tuple(w.applicant_categories)


def _conflicting_rounds(windows: list[DiscoveredWindow]) -> bool:
    return len({_identity(w) for w in windows}) != len(windows)


def _detail_windows(
    html: str, programme: DiscoveredProgramme
) -> list[DiscoveredWindow]:
    page = BeautifulSoup(html, "html.parser")
    titles = {_normalise_text(el.get_text(" ", strip=True)) for el in page.select("h1")}
    if programme.name not in titles:
        raise ValueError("Programme title mismatch")
    header = page.find("div", class_="title-bg", string="Study Mode")
    if not header:
        raise ValueError("Study mode missing")
    modes = []
    for cell in header.parent.find_next_siblings("div"):
        if not cell.select_one(".content-bg") or cell.select_one(".title-bg"):
            break
        modes.append(_normalise_text(cell.get_text(" ", strip=True)))
    columns = page.select(
        ".field--name-field-programmes-ad-a, .field--name-field-programmes-ad-b"
    )
    if (
        modes not in (["Full-time"], ["Part-time"], ["Full-time", "Part-time"])
        or len(columns) not in (1, len(modes))
        or (
            len(modes) == 2
            and len(columns) == 1
            and columns[0].find_parent(class_="col-lg-4")
        )
        or any(
            f"field--name-field-programmes-ad-{letter}" not in column["class"]
            for letter, column in zip("ab", columns, strict=False)
        )
    ):
        raise ValueError("Unconfirmed study mode and deadline columns")

    # The central index concatenates the full-time and part-time columns.
    # Require the same set of dated rounds, but preserve the detail headings.
    expected = {(_identity(w), w.closes_at) for w in programme.windows}
    if len(columns) == 2 and _normalise_text(
        columns[0].get_text(" ")
    ) == _normalise_text(columns[1].get_text(" ")):
        # Identical full-time and part-time schedules are one shared window.
        columns = columns[:1]
    actual = set()
    windows = []
    for index, column in enumerate(columns):
        mode = modes[index] if len(columns) > 1 or len(modes) == 1 else None
        items = _parse_windows(column)
        if not items or _conflicting_rounds(items):
            raise ValueError("Unresolved dates within a single study mode")
        for window in items:
            actual.add((_identity(window), window.closes_at))
            if mode:
                window.round += f" ({mode})"
            window.source_url = programme.source_url
            snippet = f"{programme.name}. Study Mode {mode or ' / '.join(modes)}. {window.closing_evidence}"
            window.closing_evidence = snippet
            window.deadline_evidence = DeadlineObservation(
                basis="exact",
                excerpt=snippet,
                date_text=DATE_RE.search(snippet)["date"],
                source_url=programme.source_url,
            )
            windows.append(window)
    if actual != expected:
        raise ValueError("Catalogue and detail deadlines disagree")
    return windows


def _parse_windows(node) -> list[DiscoveredWindow]:
    windows: list[DiscoveredWindow] = []
    seen: set[tuple[str, str, tuple[str, ...]]] = set()
    # Keep inline superscripts (e.g. 2<sup>nd</sup>) attached to the round.
    for br in node.find_all("br"):
        br.replace_with("\n")
    for block in node.find_all(["p", "li"]):
        block.insert_before("\n")
    for raw_segment in node.get_text().splitlines():
        segment = _normalise_text(raw_segment)
        match = DATE_RE.search(segment)
        if match is None or DATE_RE.search(segment, match.end()):
            continue
        label = segment[: match.start()].strip(" :-–")
        suffix = segment[match.end() :].strip()
        if label and not re.fullmatch(
            r"(?:\d+(?:st|nd|rd|th)|first|second|third|main|final|early|priority|clearing)"
            r"\s+round|for (?:non-)?local applicants",
            label,
            re.I,
        ):
            continue
        local = re.match(r"^\((Non-local|Local)\)", suffix, re.I)
        if suffix and not re.fullmatch(
            r"\((?:(?:Mon|Tues?|Wed|Thurs?|Fri|Sat|Sun)(?:day)?|Non-local|Local|Early Round|Applications will be reviewed on a rolling basis until quotas are filled)\)",
            suffix,
            re.I,
        ):
            continue
        if label and local:
            continue
        if not label and local:
            label = f"For {local[1]} applicants"
        elif not label and re.match(r"^\(\s*Early Round\s*\)", suffix, re.I):
            label = "Early round"
        round_label, categories = _normalise_round(label)
        closes_at = _parse_date(match.group("date"))
        key = (round_label, closes_at, tuple(categories))
        if key in seen:
            continue
        seen.add(key)
        windows.append(
            DiscoveredWindow(
                round=round_label,
                closes_at=closes_at,
                applicant_categories=categories,
                closing_evidence=segment,
            )
        )
    return windows


def _normalise_round(label: str) -> tuple[str, list[str]]:
    if not label:
        return "Main application period", ["all"]
    lowered = label.lower().replace("around", "round")
    if lowered == "for non-local applicants":
        return "Non-local applicants", ["cuhk-non-local"]
    if lowered == "for local applicants":
        return "Local applicants", ["cuhk-local"]
    if lowered == "round":
        return "Main round", ["all"]
    clean = re.sub(r"\s+", " ", lowered).strip()
    if re.match(r"^\d+(?:st|nd|rd|th)\s", clean):
        return clean, ["all"]
    return clean.capitalize(), ["all"]


def _degree_type(title: str) -> str | None:
    excluded = (
        "Doctor of ",
        "Juris Doctor",
        "PgD ",
        "Postgraduate Certificate",
    )
    if title.startswith(excluded):
        return None
    for prefix, degree in (
        ("MSc in ", "MSc"),
        ("MSSc in ", "MSSc"),
        ("MA in ", "MA"),
        ("MBA in ", "MBA"),
        ("Executive MBA", "MBA"),
        ("MBA", "MBA"),
        ("Executive Master of ", "Master"),
        ("Master of ", "Master"),
        ("Dual Degree - MSc in ", "MSc"),
    ):
        if title.startswith(prefix):
            return degree
    return None


def _programme_id(title: str) -> str:
    rules = (
        (r"^MSc in (.+)$", "msc"),
        (r"^MSSc in (.+)$", "mssc"),
        (r"^MA in (.+)$", "ma"),
        (r"^MBA in (.+)$", "mba"),
        (r"^Executive Master of (.+)$", "executive-master"),
        (r"^Master of (.+)$", "master"),
    )
    for pattern, suffix in rules:
        match = re.match(pattern, title, flags=re.IGNORECASE)
        if match:
            return f"cuhk-{_slug(match.group(1))}-{suffix}"
    return f"cuhk-{_slug(title)}"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _parse_date(value: str) -> str:
    normalised = re.sub(r"\s+", " ", value.strip())
    for pattern in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(normalised, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unsupported CUHK date: {value}")


def _normalise_text(value: str) -> str:
    return " ".join(value.replace("\u00a0", " ").split())
