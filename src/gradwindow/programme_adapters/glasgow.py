from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

CATALOG_URL = "https://www.gla.ac.uk/postgraduate/taught/"
APPLICATION_URL = "https://www.gla.ac.uk/postgraduate/apply/"
UNIVERSITY_ID = "university-of-glasgow"

MASTER_DEGREE_RE = re.compile(
    r"\b(MSc(?:\(MedSci\))?|MRes|MLitt|MEd|LLM|MBA|MAcc|MPH|MTh|MMus|MFin)\b"
)
MONTHS = (
    r"January|February|March|April|May|June|July|August|September|"
    r"October|November|December"
)
ROUND_RE = re.compile(
    rf"Round\s+(?P<round>\d+)\s+application dates:\s+"
    rf"(?P<opens>\d{{1,2}}\s+(?:{MONTHS})\s+20\d{{2}})\s+to\s+"
    rf"(?P<closes>\d{{1,2}}\s+(?:{MONTHS})\s+20\d{{2}})",
    flags=re.IGNORECASE,
)
ENTRY_RE = re.compile(r"For entry in (September (20\d{2}))")
FULL_DATE = rf"\d{{1,2}}(?:st|nd|rd|th)? (?:{MONTHS}) 20\d{{2}}"
HEADING_ROUND = re.compile(rf"Round (\d+): ({FULL_DATE}) to ({FULL_DATE})")
ONCE_PER_YEAR = (
    "prospective students are only allowed to apply to each programme once per year."
)
ATAS_OFFER = "apply for an ATAS certificate immediately, unless exempt"
ATAS_VISA = "apply for an ATAS certificate before commencing your programme of study and applying for your visa or extension of stay."
HOME_RE = re.compile(
    rf"Home applicants\s+(?P<closes>\d{{1,2}}\s+(?:{MONTHS})\s+20\d{{2}})",
    flags=re.IGNORECASE,
)


class GlasgowAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL

    def __init__(
        self,
        minimum_expected_programmes: int = 180,
        detail_workers: int = 8,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.detail_workers = detail_workers

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        catalog = self.parse_catalog(fetcher(self.catalog_url))
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            programmes = list(
                executor.map(
                    lambda programme: self._parse_detail(
                        programme,
                        fetcher(programme.source_url),
                    ),
                    catalog.programmes,
                )
            )
        return self._catalog_from_programmes(programmes)

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        list_node = soup.select_one("ul.programme-list")
        if list_node is None:
            raise ValueError("Glasgow taught programme list was not found")
        programmes = [
            programme
            for link in list_node.select('a[href*="/postgraduate/taught/"]')
            if (programme := self._parse_link(link)) is not None
        ]
        unique = {programme.id: programme for programme in programmes}
        programmes = sorted(unique.values(), key=lambda item: item.id)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "Glasgow catalog only contained "
                f"{len(programmes)} master's programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        return self._catalog_from_programmes(programmes)

    def _parse_link(self, link) -> DiscoveredProgramme | None:
        text = _normalise_text(link.get_text(" ", strip=True))
        match = re.match(r"(?P<title>.+?)\s+\[(?P<award>[^\]]+)\]$", text)
        if match is None:
            return None
        title = _normalise_text(match.group("title"))
        award = _normalise_text(match.group("award"))
        degree_type = _degree_type(award)
        if degree_type is None:
            return None
        source_url = urljoin(self.catalog_url, link["href"])
        if not source_url.startswith(CATALOG_URL):
            return None
        return DiscoveredProgramme(
            id=_programme_id(title, degree_type),
            name=f"{degree_type} {title}",
            degree_type=degree_type,
            faculty="",
            department="",
            source_url=source_url,
            application_url=self.application_url,
            windows=[],
            deadline_text=(
                "The Glasgow taught degree A-Z identifies this master's programme; "
                "exact application rounds are published on the programme page."
            ),
            parse_status="no-deadline",
        )

    def _catalog_from_programmes(
        self,
        programmes: list[DiscoveredProgramme],
    ) -> DiscoveredCatalog:
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)

    def _parse_detail(
        self,
        programme: DiscoveredProgramme,
        html: str,
    ) -> DiscoveredProgramme:
        soup = BeautifulSoup(html, "html.parser")
        headings = [
            h for h in soup.select("h2") if _label(h) == "Application deadlines"
        ]
        if len(headings) != 1:
            return programme
        nodes = []
        for node in headings[0].find_next_siblings():
            if node.name == "h2":
                break
            nodes.append(node)
        text = " ".join(_label(node) for node in nodes)
        # A different intake may introduce its own rounds or UK cut-off.
        # Leave mixed or unsupported calendars for a source review.
        if any(
            n.name in ("h3", "h4", "h5", "h6")
            and _label(n).lower().startswith("for entry")
            and not (n.name in ("h3", "h4") and ENTRY_RE.fullmatch(_label(n)))
            for n in nodes
        ):
            return replace(programme, deadline_text=text[:1600])
        entries = [
            i
            for i, n in enumerate(nodes)
            if n.name in ("h3", "h4") and ENTRY_RE.fullmatch(_label(n))
        ]
        if not entries:
            windows = _legacy_observations(text)
        else:
            page = _label(soup).lower()
            if "will not be running" in page or any(
                re.search(
                    rf"applications (?:are |have )?(?:now )?closed for {intake.lower()}\b",
                    page,
                )
                for intake in (
                    _label(nodes[i]).removeprefix("For entry in ") for i in entries
                )
            ):
                return programme
            calendars = [
                _calendar(nodes[start:end], programme.source_url)
                for start, end in zip(entries, [*entries[1:], len(nodes)], strict=True)
            ]
            # Repeated identical calendars are harmless. Two different schedules
            # on one page need a scope review before either can be published.
            if any(c != calendars[0] for c in calendars[1:]):
                return replace(programme, deadline_text=text[:1600])
            windows = calendars[0]
            # Some pages also show the general pre-visa instruction above
            # a stricter programme-specific requirement in the deadline tab.
            statements = [_label(p) for p in soup.select("p") if "ATAS" in p.get_text()]
            atas = next(
                (
                    s
                    for marker in (ATAS_OFFER, ATAS_VISA)
                    for s in statements
                    if marker in s
                ),
                None,
            )
            if atas:
                for window in windows:
                    if window.closing_evidence:
                        window.closing_evidence += " " + atas
        if not windows:
            return programme
        links = {
            a["href"].strip()
            for a in nodes
            if a.name == "a"
            and _label(a) == "Apply now"
            and _official_portal(a.get("href", "").strip())
        }
        return replace(
            programme,
            application_url=next(iter(links))
            if len(links) == 1
            else self.application_url,
            windows=windows,
            deadline_text=text[:1600],
            parse_status="incomplete"
            if any(window.opens_at is None or not window.intake for window in windows)
            else "parsed",
        )


def _label(node) -> str:
    return _normalise_text(node.get_text(" ", strip=True))


def _official_portal(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.netloc in {
        "uogapply.mycampus.gla.ac.uk",
        "uogapply.mycampus.gla.ac.uk:443",
    }


def _calendar(nodes, source_url: str) -> list[DiscoveredWindow]:
    entry = _label(nodes[0])
    intake, year_text = ENTRY_RE.fullmatch(entry).groups()
    year = int(year_text)
    # The deadline tab can include a separate language test section before
    # its Apply now link. It is not part of the admissions calendar.
    for i, node in enumerate(nodes):
        if node.name == "h3" and _label(node) in {
            "More information about this programme",
            "Accepted English Language Tests",
        }:
            if any(_label(n).startswith("Round ") for n in nodes[i:]):
                return []
            nodes = nodes[:i]
            break
    headings = [_label(n) for n in nodes[1:] if n.name in ("h3", "h4", "h5", "h6")]
    scope = ["International & EU applicants", "International application rounds"]
    if headings[:2] == scope:
        category, label = "international-and-eu", "International and EU"
    elif headings[:1] == ["All applicant round dates"]:
        scope = headings[:1]
        category, label = "all", "All applicants"
    elif headings == ["All applicants"]:
        scope = []
        category, label = "all", "All applicants"
    else:
        return []

    windows = []
    condition = next(
        (_label(n) for n in nodes if n.name == "p" and ONCE_PER_YEAR in _label(n)), ""
    )
    for line in headings[len(scope) :]:
        if not line.startswith("Round "):
            break
        match = HEADING_ROUND.fullmatch(line)
        if not match or int(match[1]) != len(windows) + 1:
            return []
        start = _parse_glasgow_date(match[2])
        end = _parse_glasgow_date(match[3])
        if (
            not start
            or not end
            or not (f"{year - 1}-09-01" <= start <= end < f"{year}-09-01")
        ):
            return []
        if windows and start <= windows[-1].closes_at:
            return []
        windows.append(
            DiscoveredWindow(
                round=f"{label} round {match[1]}",
                intake=intake,
                applicant_categories=[category],
                opens_at=start,
                closes_at=end,
                opens_at_basis="official",
                opening_evidence=" ".join([entry, *scope]),
                closing_evidence=f"{line} {condition}".strip(),
            )
        )
    remaining = headings[len(scope) + len(windows) :]
    if scope and not windows:
        return []
    # A standalone UK/all-applicant deadline supplies no opening date.
    audience = (
        "UK applicants" if category == "international-and-eu" else "All applicants"
    )
    if remaining and (remaining != [audience] or (windows and category == "all")):
        return []
    for i, node in enumerate(nodes[:-1]):
        if node.name != "h4" or _label(node) != audience:
            continue
        day = _label(nodes[i + 1])
        if re.fullmatch(FULL_DATE, day) and day.endswith(year_text):
            closes_at = _parse_glasgow_date(day)
            if not closes_at or closes_at >= f"{year}-09-01":
                return []
            windows.append(
                DiscoveredWindow(
                    round=audience,
                    intake=intake,
                    closes_at=closes_at,
                    deadline_evidence=DeadlineObservation(
                        basis="exact",
                        excerpt=f"{entry} | {audience} | {day}",
                        date_text=day,
                        source_url=source_url,
                    ),
                    applicant_categories=[
                        "domestic-students" if audience == "UK applicants" else "all"
                    ],
                )
            )
    return windows


def _legacy_observations(text: str) -> list[DiscoveredWindow]:
    """Retain undated-entry observations without inventing their intake year."""
    if "International & EU applicants" not in text:
        return []
    windows = []
    for match in ROUND_RE.finditer(text):
        start = _parse_glasgow_date(match["opens"])
        end = _parse_glasgow_date(match["closes"])
        if not start or not end or start > end:
            return []
        windows.append(
            DiscoveredWindow(
                round=f"International and EU round {match['round']}",
                applicant_categories=["international-and-eu"],
                opens_at=start,
                closes_at=end,
                opens_at_basis="intake-unconfirmed",
            )
        )
    if match := HOME_RE.search(text):
        end = _parse_glasgow_date(match["closes"])
        if not end:
            return []
        windows.append(
            DiscoveredWindow(
                round="Home applicants",
                applicant_categories=["domestic-students"],
                closes_at=end,
            )
        )
    return windows


def _degree_type(award: str) -> str | None:
    match = MASTER_DEGREE_RE.search(award)
    return match.group(1) if match else None


def _parse_glasgow_date(value: str) -> str | None:
    value = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", value)
    try:
        return datetime.strptime(_normalise_text(value), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def _programme_id(title: str, degree_type: str) -> str:
    return f"glasgow-{_slug(title)}-{_slug(degree_type)}"


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _normalise_text(value: str) -> str:
    return " ".join(value.replace("\u00a0", " ").split())
