from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import partial
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "psl-university"
CATALOG_URL = "https://www.psl.eu/formation/?_training_level=master"
APPLICATION_URL = (
    "https://www.psl.eu/admission/candidater/admissions-en-master/candidater-master/"
)
EXISTING_COMPUTER_SCIENCE_ID = "psl-computer-science-master"
EXISTING_COMPUTER_SCIENCE_URL = "https://psl.eu/formation/master-informatique"

_MONTHS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}
_MONTH_PATTERN = "|".join(_MONTHS)
_RANGE_RE = re.compile(
    rf"(?:(?:du|de)\s+)?"
    rf"(?P<open_day>\d{{1,2}})(?:er)?\s+"
    rf"(?P<open_month>{_MONTH_PATTERN})"
    rf"(?:\s+(?P<open_year>20\d{{2}}))?\s*"
    rf"(?:au|a|[-–])\s*"
    rf"(?P<close_day>\d{{1,2}})(?:er)?\s+"
    rf"(?P<close_month>{_MONTH_PATTERN})"
    rf"(?:\s+(?P<close_year>20\d{{2}}))?",
    re.I,
)
_APPLICATION_CONTEXT_RE = re.compile(
    r"candidat|depot|dossier|application|postul|session|phase complementaire",
    re.I,
)


class PSLAdapter(BaseProgrammeAdapter):
    """Discover PSL master's and master-grade programmes from its official view."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Fall 2027"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (APPLICATION_URL,)

    def __init__(
        self,
        minimum_expected_programmes: int = 55,
        workers: int = 8,
        intake_year: int = 2027,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.workers = workers
        self.intake_year = intake_year
        self.intake = f"Fall {intake_year}"

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        first_page = _fetch_with_retry(fetcher, CATALOG_URL)
        if "crd--formation__level" in first_page:
            return _current_catalog(first_page, fetcher, self)
        page_count = _page_count(first_page)
        page_urls = [f"{CATALOG_URL}&page={page}" for page in range(1, page_count)]
        with ThreadPoolExecutor(max_workers=min(self.workers, 4)) as executor:
            remaining_pages = list(
                executor.map(partial(_fetch_with_retry, fetcher), page_urls)
            )
        catalogue_pages = [first_page, *remaining_pages]
        records = _catalog_records(catalogue_pages)
        if len(records) < self.minimum_expected_programmes:
            raise ValueError(
                "PSL's official master filter only contained "
                f"{len(records)} programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )

        detail_urls = [record["url"] for record in records]
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            details = list(
                executor.map(partial(_fetch_with_retry, fetcher), detail_urls)
            )
        programmes = [
            _programme(record, html, intake_year=self.intake_year)
            for record, html in zip(records, details, strict=True)
        ]
        programmes.sort(key=lambda item: item.id)
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


# Preserve valid programme identities across PSL's migration to WordPress.
_OLD_IDS = {
    "informatique": EXISTING_COMPUTER_SCIENCE_ID,
    "cycle-ingenieur-espci-paris-psl": "psl-cycle-ingenieur-espci-paris",
    "cycle-ingenieur-chimie-paristech-psl": "psl-cycle-ingenieur-ecole-nationale-superieure-de-chimie-de-paris-psl",
    "diplome-de-lecole-normale-superieure-psl": "psl-diplome-de-lens-psl",
    "mode-et-matiere-enamoma-psl": "psl-enamoma",
    "politiques-publiques-et-developpement-economie-appliquee": "psl-master-economie-appliquee-ppd",
    "archives-technologies-numeriques-appliquees-a-lhistoire": "psl-master-archives",
    "sciences-economiques-et-sociales-ioes": "psl-master-institutions-organisations-economie-et-societe",
    "management-organisations": "psl-master-management-et-organisations",
    "marketing-strategie": "psl-master-marketing-et-strategie",
    "sciences-de-lunivers-et-technologies-spatiales": "psl-master-sciences-de-l-univers-et-technologies-spatiales",
    "sciences-de-la-terre-et-des-planetes-environnement": "psl-master-sciences-de-la-planete",
}
_TITLE_ALIASES = {
    "archives technologies numeriques appliquees a l histoire": "archives tnah",
    "civilisations cultures et societes": "civilisations cultures et societe",
    "sciences des religions et societes srs": "sciences des religions et societe",
    "sciences economiques et sociales ioes": "sciences economiques et sociales",
    "controle audit reporting financier carf": "controle audit reporting financier",
    "mode et matiere enamoma psl": "mode et matiere",
    "systemes d information reseaux et numerique": "systemes d information et reseaux numeriques",
    "intelligence artificielle et societe": "ia et societe",
    "politiques publiques et developpement economie appliquee": "politiques publiques et developpement",
}
_PORTALS = {
    "www.monmaster.gouv.fr": "Mon Master",
    "espacecandidature.psl.eu": "TALENT",
    "dauphine.psl.eu": "MyCandidature",
    "pse-application.eu": "PSE",
}
# These courses have their own dated M1/M2 notices, including a cross-year
# exception for Physics. Never replace a missing notice with the central dates.
_DETAIL_CALENDARS = {
    "physique",
    "ingenierie quantique",
    "energie",
    "ingenierie de la sante",
    "sciences et genie des materiaux",
    "sciences de la terre et des planetes environnement",
    "science de la durabilite",
    "ia et societe",
}


def _programme_slug(url: str) -> str:
    segment = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub("[^a-z0-9-]+", "-", _fold(unquote(segment)).lower()).strip("-")
    if not slug:
        raise ValueError(f"PSL programme URL lacks a usable slug: {url}")
    return slug


def _title_key(title: str) -> str:
    key = re.sub("[^a-z0-9]+", " ", _fold(title).lower().replace("&", " et ")).strip()
    return _TITLE_ALIASES.get(key, key)


def _portals(html: str, year: int) -> dict[str, tuple[str, str, str, str]]:
    portals = {}
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select(".wp-block-blockparty-accordion-item")
    if not items:
        raise ValueError("PSL admissions page contained no portal sections")
    for item in items:
        paragraphs = {
            _fold(_normalise(p.get_text(" ", strip=True))).lower(): p
            for p in item.select("p")
        }
        names = paragraphs.get("masters psl concernes")
        if names is None:
            continue
        listing = names.find_next_sibling()
        if listing is None or listing.name != "ul":
            continue
        dates = next(
            (
                _normalise(p.get_text(" ", strip=True))
                for s, p in paragraphs.items()
                if s.startswith(("dates de candidature", "depot des candidatures"))
            ),
            "",
        )
        platform = next(
            (
                p
                for s, p in paragraphs.items()
                if s.startswith("plateforme de candidature")
            ),
            None,
        )
        link = platform.select_one("a[href]") if platform else None
        if link is None:
            continue
        url = link["href"]
        portal = _PORTALS.get(urlparse(url).hostname)
        periods = _application_windows(
            dates, source_url=APPLICATION_URL, intake_year=year
        )
        if not portal or len(periods) != 1 or "m2" in dates.lower():
            continue
        for li in listing.find_all("li"):
            name = _normalise(li.get_text(" ", strip=True))
            if "procédure spécifique" in name.lower():
                continue
            key = _title_key(name)
            # Life Sciences uses different portals for its tracks.
            if key.startswith("sciences du vivant parcours "):
                continue
            portals[key] = (url, portal, dates, name)
    return portals


def _current_catalog(
    first: str, fetcher: Callable[[str], str], adapter: PSLAdapter
) -> DiscoveredCatalog:
    soup = BeautifulSoup(first, "html.parser")
    last = max(
        (
            int(x)
            for a in soup.select('a[href*="_pagination="]')
            for x in parse_qs(urlparse(a["href"]).query).get("_pagination", [])
            if x.isdigit()
        ),
        default=1,
    )
    with ThreadPoolExecutor(max_workers=min(4, adapter.workers)) as executor:
        pages = [
            first,
            *executor.map(
                partial(_fetch_with_retry, fetcher),
                [f"{CATALOG_URL}&_pagination={i}" for i in range(2, last + 1)],
            ),
        ]
    records = {}
    for page in pages:
        soup = BeautifulSoup(page, "html.parser")
        levels = soup.select(".crd--formation__level")
        # The server advertises the unfiltered pager, including empty tail pages.
        if not levels and "Aucun résultat trouvé" not in soup.get_text(" ", strip=True):
            raise ValueError("PSL catalogue page contained no programme cards")
        for level in levels:
            if level.get_text(strip=True) != "Master":
                continue
            link = level.parent.select_one("h2 a[href]")
            if not link:
                raise ValueError("PSL master card lacks a link")
            url = urljoin(CATALOG_URL, link["href"])
            if urlparse(url).hostname not in {"psl.eu", "www.psl.eu"}:
                continue
            slug = _programme_slug(url)
            grade = slug.startswith(("diplome-", "cycle-", "jouer-"))
            prefix = "psl-" if grade or slug.startswith("master-") else "psl-master-"
            pid = _OLD_IDS.get(slug, prefix + slug)
            name = _normalise(link.get_text(" ", strip=True))
            faculty = level.parent.select_one(
                ".crd--formation__registration-institution"
            )
            records[pid] = DiscoveredProgramme(
                id=pid,
                name=name if grade else f"Master {name}",
                degree_type="Grade de master" if grade else "Master",
                faculty=faculty.get_text(" ", strip=True)
                if faculty
                else "Université PSL",
                department="",
                source_url=url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text="No confirmed application period for this programme on PSL's M1 portal calendar.",
                parse_status="no-deadline",
                retrieval_method="official-html",
                evidence_quality="official-full-text",
            )
    if len(records) < adapter.minimum_expected_programmes:
        raise ValueError(
            f"PSL catalogue contained {len(records)} programmes; expected at least {adapter.minimum_expected_programmes}"
        )
    calendar = _fetch_with_retry(fetcher, APPLICATION_URL)
    portals = _portals(calendar, adapter.intake_year)
    detail_records = []
    for programme in records.values():
        key = _title_key(programme.name.removeprefix("Master "))
        if key in _DETAIL_CALENDARS:
            detail_records.append(programme)
            continue
        if key not in portals:
            continue
        url, portal, dates, name = portals[key]
        programme.application_url = url
        programme.deadline_text = f"{name} — M1 {portal}: {dates}"
        programme.evidence_document_hash = hashlib.sha256(calendar.encode()).hexdigest()
        programme.windows = _application_windows(
            dates, source_url=APPLICATION_URL, intake_year=adapter.intake_year
        )
        for w in programme.windows:
            w.round = f"{adapter.intake} M1 {portal}"
            if portal == "Mon Master":
                w.applicant_categories = ["mon-master-eligible"]
        programme.parse_status = "parsed"
    with ThreadPoolExecutor(max_workers=min(adapter.workers, 4)) as executor:
        htmls = executor.map(
            partial(_fetch_with_retry, fetcher), [p.source_url for p in detail_records]
        )
        for programme, html in zip(detail_records, htmls, strict=True):
            _detail_periods(programme, html, adapter.intake_year)
    return DiscoveredCatalog(
        application_opens_at=None,
        programmes=sorted(records.values(), key=lambda p: p.id),
    )


def _detail_periods(programme: DiscoveredProgramme, html: str, year: int) -> None:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.main or soup
    text = _fold(_normalise(main.get_text(" ", strip=True))).lower()
    evidence = []
    for match in _RANGE_RE.finditer(text):
        context = text[max(0, match.start() - 110) : match.start()]
        scope = re.search(
            r"(?:candidatures?\s+\(?(m[12])\)?|\((m[12])\)\s*:\s*candidatures?"
            r"|candidatures?\s*(?:master\s*)?\(?(m1\s*(?:et|/)\s*m2)\)?"
            r"(?:\s*\|\s*session\s*#(\d+))?(?:\s+dates de candidature)?)\s*:?\s*$",
            context,
        )
        if not scope:
            continue
        labels = ["M1", "M2"] if scope[3] else [(scope[1] or scope[2]).upper()]
        session = f" session {scope[4]}" if scope[4] else ""
        excerpt = text[match.start() - len(scope[0]) : match.end()]
        for label in labels:
            for w in _application_windows(
                excerpt, source_url=programme.source_url, intake_year=year
            ):
                w.round = f"Fall {year} {label}{session}"
                if w not in programme.windows:
                    programme.windows.append(w)
                if excerpt not in evidence:
                    evidence.append(excerpt)
    if programme.windows:
        programme.deadline_text = " | ".join(evidence)
        programme.evidence_document_hash = hashlib.sha256(html.encode()).hexdigest()
        programme.parse_status = "parsed"
        link = main.select_one('a[href^="https://espacecandidature.psl.eu/"]')
        if link:
            programme.application_url = link["href"]


def _fetch_with_retry(
    fetcher: Callable[[str], str],
    url: str,
    attempts: int = 3,
) -> str:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return fetcher(url)
        except Exception as error:
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(0.25 * (attempt + 1))
    if last_error is None:
        raise ValueError("attempts must be greater than zero")
    raise last_error


def _page_count(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    last_link = soup.select_one("a[rel~=last][href]")
    if last_link is None:
        return 1
    query = parse_qs(urlparse(last_link["href"]).query)
    try:
        return int(query["page"][0]) + 1
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(
            "PSL master catalogue had an invalid last-page link"
        ) from error


def _catalog_records(pages: list[str]) -> list[dict]:
    records: dict[str, dict] = {}
    for html in pages:
        soup = BeautifulSoup(html, "html.parser")
        page_links = soup.select("a.formation_row[href]")
        if not page_links:
            raise ValueError("PSL master catalogue page contained no programme rows")
        for link in page_links:
            url = urljoin("https://psl.eu", link["href"])
            if urlparse(url).netloc not in {"psl.eu", "www.psl.eu"}:
                continue
            records[url] = {
                "url": url.replace("https://www.psl.eu", "https://psl.eu"),
                "catalogue_name": _normalise(link.get_text(" ", strip=True)),
            }
    return list(records.values())


def _programme(record: dict, html: str, *, intake_year: int) -> DiscoveredProgramme:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1")
    if heading is None:
        raise ValueError(f"PSL programme page did not contain a title: {record['url']}")
    title = _normalise(heading.get_text(" ", strip=True))
    slug = _programme_slug(record["url"])
    is_national_master = slug.startswith("master-")
    programme_id = f"psl-{slug}"
    name = f"Master {title}" if is_national_master else title
    degree_type = "Master" if is_national_master else "Grade de master"
    faculty = _operator(record["url"], soup)
    application_url = APPLICATION_URL
    if record["url"] == EXISTING_COMPUTER_SCIENCE_URL:
        programme_id = EXISTING_COMPUTER_SCIENCE_ID
        name = "Master Informatique"
        faculty = "Dauphine-PSL, ENS-PSL and MINES Paris-PSL"
        application_url = "https://www.monmaster.gouv.fr/"

    section_text = _admission_text(soup)
    windows = _application_windows(
        section_text,
        source_url=record["url"],
        intake_year=intake_year,
    )
    return DiscoveredProgramme(
        id=programme_id,
        name=name,
        degree_type=degree_type,
        faculty=faculty,
        department="",
        source_url=record["url"],
        application_url=application_url,
        windows=windows,
        deadline_text=section_text
        or "The official PSL programme page does not publish an admissions calendar.",
        parse_status="parsed" if windows else "no-deadline",
        retrieval_method="official-html",
        evidence_quality="official-full-text",
        evidence_document_hash=hashlib.sha256(html.encode("utf-8")).hexdigest(),
    )


def _operator(source_url: str, soup: BeautifulSoup) -> str:
    for heading in soup.find_all("h3"):
        label = _fold(_normalise(heading.get_text(" ", strip=True))).lower()
        if not label.startswith("etablissement psl operateur"):
            continue
        container = heading.parent
        names = []
        for image in container.select(".etablissement_element img[alt]"):
            name = re.sub(r"^Logo\s+", "", image["alt"], flags=re.I).strip(" ,-")
            if name and name not in names:
                names.append(name)
        return ", ".join(names) or "Université PSL"
    if soup.find("h1") is None:
        raise ValueError(f"PSL programme page did not contain a title: {source_url}")
    return "Université PSL"


def _admission_text(soup: BeautifulSoup) -> str:
    sections = []
    for heading in soup.find_all(["h2", "h3", "h4"]):
        label = _fold(_normalise(heading.get_text(" ", strip=True))).lower()
        if not any(
            marker in label
            for marker in (
                "admission",
                "candidature",
                "modalites et calendrier",
                "quand postuler",
            )
        ):
            continue
        level = int(heading.name[1])
        parts = [_normalise(heading.get_text(" ", strip=True))]
        for sibling in heading.next_siblings:
            if isinstance(sibling, Tag) and re.fullmatch(r"h[1-6]", sibling.name or ""):
                if int(sibling.name[1]) <= level:
                    break
            if isinstance(sibling, Tag):
                text = _normalise(sibling.get_text(" ", strip=True))
                if text:
                    parts.append(text)
        text = _normalise(" ".join(parts))
        if text and text not in sections:
            sections.append(text)
    return _normalise(" ".join(sections))[:4000]


def _application_windows(
    text: str,
    *,
    source_url: str,
    intake_year: int,
) -> list[DiscoveredWindow]:
    folded = _fold(text).lower()
    windows = []
    seen = set()
    for match in _RANGE_RE.finditer(folded):
        context = folded[max(0, match.start() - 100) : match.start()]
        if _APPLICATION_CONTEXT_RE.search(context) is None:
            continue
        open_year = match.group("open_year")
        close_year = match.group("close_year")
        if open_year is None and close_year is None:
            continue
        open_year_number = int(open_year or close_year)
        close_year_number = int(close_year or open_year)
        if close_year_number != intake_year:
            continue
        opens_at = _date(
            open_year_number,
            match.group("open_month"),
            int(match.group("open_day")),
        )
        closes_at = _date(
            close_year_number,
            match.group("close_month"),
            int(match.group("close_day")),
        )
        if opens_at > closes_at:
            continue
        round_label = _round_label(context)
        key = (round_label, opens_at, closes_at)
        if key in seen:
            continue
        seen.add(key)
        windows.append(
            DiscoveredWindow(
                round=f"Fall {intake_year} {round_label}".strip(),
                opens_at=opens_at,
                closes_at=closes_at,
                applicant_categories=["all"],
                intake=f"Fall {intake_year}",
                source_url=source_url,
            )
        )
    windows.sort(key=lambda item: (item.opens_at or "", item.closes_at, item.round))
    return windows


def _round_label(context: str) -> str:
    matches = re.findall(
        r"(session\s+\d+|m[12]|master\s+[12]|phase\s+complementaire)",
        context,
        re.I,
    )
    if not matches:
        return "application period"
    value = matches[-1].lower()
    value = re.sub(r"master\s+", "M", value, flags=re.I)
    return value.replace("phase complementaire", "supplementary phase")


def _date(year: int, month: str, day: int) -> str:
    return date(year, _MONTHS[month.lower()], day).isoformat()


def _fold(value: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(character)
    )


def _normalise(value: str) -> str:
    return " ".join(value.replace("\u200b", " ").split())
