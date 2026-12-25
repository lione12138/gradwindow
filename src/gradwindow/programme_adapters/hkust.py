from __future__ import annotations

import concurrent.futures
import re
import unicodedata
from dataclasses import replace
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "the-hong-kong-university-of-science-and-technology"
CATALOG_URL = (
    "https://prog-crs.hkust.edu.hk/pgprog/print_result.php?"
    "is_s=Y&degree%5B%5D=MSC&degree%5B%5D=MA&degree%5B%5D=MPM&"
    "degree%5B%5D=MPP&year=2027-28"
)
APPLICATION_URL = "https://fytgs.hkust.edu.hk/apply"

MONTHS = (
    "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|"
    "January|February|March|April|June|July|August|September|October|"
    "November|December"
)
DATE_RE = re.compile(
    rf"(?P<date>\d{{1,2}}\s+(?:{MONTHS})\s+20\d{{2}})"
    rf"\s*(?:\((?P<round>Round\s+\d+)\))?",
    flags=re.IGNORECASE,
)


class HKUSTAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    application_opens_at_basis = "inferred-cycle-default"
    intake = "September 2027"

    def __init__(
        self,
        minimum_expected_programmes: int = 35,
        *,
        detail_workers: int = 6,
        cycle_start_year: int = 2027,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.detail_workers = detail_workers
        self.cycle_start_year = cycle_start_year
        self.cycle_label = f"{cycle_start_year}/{str(cycle_start_year + 1)[-2:]}"
        self.cycle_path = f"{cycle_start_year}-{str(cycle_start_year + 1)[-2:]}"
        self.catalog_url = CATALOG_URL.rsplit("year=", 1)[0] + f"year={self.cycle_path}"
        self.intake = f"September {cycle_start_year}"
        self.application_opens_at = None

    def parse_catalog_from_fetcher(self, fetcher) -> DiscoveredCatalog:
        programmes = self.parse_catalog(fetcher(self.catalog_url)).programmes

        def parse_one(programme: DiscoveredProgramme) -> DiscoveredProgramme:
            try:
                return self._parse_detail(programme, fetcher(programme.source_url))
            except Exception as exc:
                return replace(
                    programme,
                    deadline_text=(
                        "Programme found in HKUST's official program catalog, but "
                        f"the detail page could not be fetched: {type(exc).__name__}: "
                        f"{str(exc)[:180]}"
                    ),
                    parse_status="no-deadline",
                )

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.detail_workers
        ) as executor:
            detailed = list(executor.map(parse_one, programmes))
        return DiscoveredCatalog(
            application_opens_at=self.application_opens_at, programmes=detailed
        )

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        soup = BeautifulSoup(html, "html.parser")
        programmes: dict[str, DiscoveredProgramme] = {}
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if f"/pgprog/{self.cycle_path}/" not in href:
                continue
            text = _normalise_text(link.get_text(" ", strip=True))
            degree_type = _degree_type(text)
            if degree_type is None:
                continue
            source_url = urljoin("https://prog-crs.hkust.edu.hk", href)
            programme_id = f"hkust-{_slug(source_url.rstrip('/').split('/')[-1])}"
            programmes[programme_id] = DiscoveredProgramme(
                id=programme_id,
                name=_catalogue_name(text),
                degree_type=degree_type,
                faculty="",
                department="",
                source_url=source_url,
                application_url=self.application_url,
                windows=[],
                deadline_text="Programme found in HKUST's official program catalog.",
                parse_status="no-deadline",
            )
        values = sorted(programmes.values(), key=lambda item: item.id)
        if len(values) < self.minimum_expected_programmes:
            raise ValueError(
                f"HKUST catalog only contained {len(values)} taught master's "
                f"programmes; expected at least {self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(application_opens_at=None, programmes=values)

    def _parse_detail(
        self,
        programme: DiscoveredProgramme,
        html: str,
    ) -> DiscoveredProgramme:
        soup = BeautifulSoup(html, "html.parser")
        text = _normalise_text(soup.get_text(" ", strip=True))
        title = (
            _extract_between(text, "Award Title", "Award Title (Chinese)")
            or programme.name
        )
        # Existing IDs include both awards, even if one is transfer-only.
        programme_id = _programme_id(title, programme.source_url)
        department = _extract_between(text, "Offering Unit", "Program Advisor") or ""
        website = _extract_between(text, "Website", "Enquiry")
        application_url = _normalise_url(website) or programme.application_url
        links = [
            a["href"]
            for a in soup.select("a[href]")
            if _normalise_text(a.get_text(" ", strip=True)).casefold() == "apply online"
        ]
        if links == [APPLICATION_URL]:
            application_url = APPLICATION_URL
        excerpt = _application_excerpt(text)
        windows = _parse_windows(
            excerpt,
            cycle_label=self.cycle_label,
            source_url=programme.source_url,
            portal_confirmed=links == [APPLICATION_URL],
        )
        direct = _entry_award(title, text, windows)
        if direct is None:
            for window in windows:
                if window.deadline_evidence:
                    window.deadline_evidence = replace(
                        window.deadline_evidence, basis="scope-unconfirmed"
                    )
        else:
            title = direct
        return replace(
            programme,
            id=programme_id,
            name=title,
            degree_type=_degree_type(title) or programme.degree_type,
            faculty=department,
            department=department,
            application_url=application_url,
            windows=windows,
            deadline_text=excerpt or programme.deadline_text,
            parse_status="parsed" if windows else "no-deadline",
        )


def _entry_award(title: str, text: str, windows: list[DiscoveredWindow]) -> str | None:
    """Identify the directly admitting master's award on a shared page."""
    remarks = _extract_between(text, "Remarks", "INTRODUCTION") or ""
    pair = re.fullmatch(
        r"(Master of Science in (.+)) (Master of Engineering in \2)", title
    )
    if pair:
        if remarks == "MSc program is not open for admission.":
            return pair[3]
        if re.fullmatch(
            r"MEng program is only available for current MSc\([A-Z]+\) students "
            r"and is not open for new admission\.",
            remarks,
        ):
            return pair[1]
        return None
    diploma = re.fullmatch(
        r"Postgraduate Diploma in (.+) (Master of (Arts|Science) in \1)", title
    )
    if diploma:
        if remarks == "PGD program is not available for new admission.":
            return diploma[2]
        # Only consult the matched fall block, not a neighbouring intake.
        passage = windows[0].deadline_evidence if windows else None
        if (
            diploma[3] == "Science"
            and passage
            and re.search(
                r"\bPGD (?:Non-local|Local) Applicants.* MSc (?:Non-local|Local) Applicants",
                passage.excerpt,
            )
        ):
            return diploma[2]
        return None
    if title.count("Master of ") > 1 or title.startswith("Postgraduate Diploma "):
        return None
    return title


def _parse_windows(
    text: str, *, cycle_label: str, source_url: str, portal_confirmed: bool
) -> list[DiscoveredWindow]:
    semesters = list(
        re.finditer(
            rf"For {re.escape(cycle_label)} Fall Term Intake\s*"
            rf"\(commencing in (?P<start>(?:{MONTHS}) {cycle_label[:4]})\):?\s*"
            r"(?P<deadlines>.*?)(?=For 20\d{2}/\d{2} |Admissions is|Priority Round|"
            r"Applicants should apply|Back Privacy|\* Applicants are considered|$)",
            text,
            flags=re.IGNORECASE,
        )
    )
    if len(semesters) != 1:
        return []
    (fall_match,) = semesters
    start = datetime.fromisoformat(_parse_date("1 " + fall_match["start"]))
    intake = start.strftime("%B %Y")
    excerpt = text[: fall_match.end()].strip()
    before = "apply online before the application deadlines" in excerpt.casefold()
    target = fall_match["deadlines"].strip()
    # The diploma can have its own schedule preceding the master's schedule.
    if target.startswith("PGD "):
        target = target.partition(" MSc ")[2]
    # One pass over both labels prevents a search for "Local Applicants"
    # from also matching the tail of "Non-local Applicants".
    blocks = re.split(
        r"(?<![\w-])((?:Non-local|Local) Applicants)\*?\s*", target, flags=re.I
    )
    if blocks[0] or len({s.casefold() for s in blocks[1::2]}) != len(blocks[1::2]):
        return []
    windows: list[DiscoveredWindow] = []
    for label, block in zip(blocks[1::2], blocks[2::2], strict=True):
        category = (
            "hkust-non-local"
            if label.lower().startswith("non-local")
            else "hkust-local"
        )
        modes = re.split(r"\b((?:Full|Part)-time):\s*", block.strip(), flags=re.I)
        labels = [name.capitalize() for name in modes[1::2]]
        if modes[0] or not labels or len(set(labels)) != len(labels):
            continue
        observed = {}
        confirmed = portal_confirmed and not re.search(
            r"\b(?:Priority|Early) Round\b", text, re.I
        )
        for mode, schedule in zip(labels, modes[2::2], strict=True):
            rounds = set()
            for part in schedule.strip().split(";"):
                match = DATE_RE.fullmatch(part.strip())
                if not match:
                    confirmed = False
                    continue
                if int(match["date"][-4:]) not in (start.year - 1, start.year):
                    confirmed = False
                    continue
                round_name = match["round"] or ""
                if round_name in rounds:
                    confirmed = False
                rounds.add(round_name)
                observed.setdefault((round_name, match["date"]), set()).add(mode)
        for (round_name, raw_date), offered in observed.items():
            # Only merge modes agreeing on the same date and round.
            round_label = round_name or label
            if len(offered) < len(labels) or offered == {"Part-time"}:
                (mode,) = offered
                round_label = f"{mode} {round_name}".strip()
            windows.append(
                DiscoveredWindow(
                    round=round_label,
                    closes_at=_parse_date(raw_date),
                    applicant_categories=[category],
                    opens_at=None,
                    intake=intake,
                    deadline_semantics="before" if before else "on",
                    deadline_evidence=DeadlineObservation(
                        basis="exact" if confirmed else "scope-unconfirmed",
                        excerpt=excerpt,
                        date_text=raw_date,
                        source_url=source_url,
                    ),
                )
            )
    return windows


def _application_excerpt(text: str) -> str:
    start = text.find("APPLICATION")
    if start < 0:
        start = text.find("Application Deadlines")
    if start < 0:
        return ""
    end = text.find("Back Privacy", start)
    if end < 0:
        end = start + 1600
    return text[start:end]


def _extract_between(text: str, start_label: str, end_label: str) -> str | None:
    start = text.find(start_label)
    if start < 0:
        return None
    start += len(start_label)
    end = text.find(end_label, start)
    if end < 0:
        return None
    value = _normalise_text(text[start:end])
    return value or None


def _catalogue_name(text: str) -> str:
    match = re.search(r"(.+?)\s+(MSc|MA|MPM|MPP)(?:\s*/\s*PGD)?$", text)
    if match:
        return f"{match.group(2)} {match.group(1).split(' ', 1)[-1]}"
    return text


def _programme_id(title: str, source_url: str) -> str:
    slug_from_url = source_url.rstrip("/").split("/")[-1]
    rules = (
        (r"^Master of Science in (.+)$", "msc"),
        (r"^Master of Arts in (.+)$", "ma"),
        (r"^Master of Public Management$", "mpm"),
        (r"^Master of Public Policy$", "mpp"),
    )
    for pattern, suffix in rules:
        match = re.match(pattern, title, flags=re.IGNORECASE)
        if match:
            subject = match.group(1) if match.groups() else title
            return f"hkust-{_slug(subject)}-{suffix}"
    return f"hkust-{_slug(slug_from_url)}"


def _degree_type(title: str) -> str | None:
    if title.startswith("Master of Engineering in "):
        return "MEng"
    if "MSc" in title or title.startswith("Master of Science"):
        return "MSc"
    if re.search(r"\bMA\b", title) or title.startswith("Master of Arts"):
        return "MA"
    if "MPM" in title or title.startswith("Master of Public Management"):
        return "MPM"
    if "MPP" in title or title.startswith("Master of Public Policy"):
        return "MPP"
    return None


def _parse_date(value: str) -> str:
    value = _normalise_text(value).replace("Sept ", "Sep ")
    for pattern in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unsupported HKUST date: {value}")


def _slug(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_value.lower())).strip(
        "-"
    )


def _normalise_text(value: str) -> str:
    return " ".join(str(value).replace("\u00a0", " ").split())


def _normalise_url(value: str | None) -> str | None:
    if not value:
        return None
    if re.match(r"^https?://", value, flags=re.IGNORECASE):
        return value
    if "." in value and not value.startswith("/"):
        return f"https://{value}"
    return None
