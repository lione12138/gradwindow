from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Callable
from io import BytesIO
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "zhejiang-university"
CATALOG_URL = "https://iczu.zju.edu.cn/admissionsen/95467/list.htm"
APPLICATION_URL = "https://intlstudent.zju.edu.cn/"
EXISTING_CS_ID = "zju-computer-science-technology-master"

_CATALOG_TITLE_RE = re.compile(
    r"Catalog of (?P<language>Chinese|English)-taught Master's Degree "
    r"programs (?P<year>20\d{2})",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(r"\b\d(?:\.\d)?\s+years?\b", re.IGNORECASE)
_ELIGIBILITY = {
    "Only accept self-funded students": "international-self-funded",
    "For applicants with China Residence Permit only": "international-china-residence-permit",
    "only accept recommended applicants from Politecnico di Milano": "international-polimi-recommended",
    "Exclusive for the applicants nominated by Singapore University of Technology and Design": "international-sutd-nominated",
}
_RESTRICTION_RE = re.compile(
    r"\b(?:recommended applicants|only|exclusive\w*|eligib\w*|restrict\w*|limited to|"
    r"nomina\w*|residence permit|self[- ]funded|citizens? of|applicants must be|"
    r"reserved for|partner universit\w*|nationality|must hold a visa)\b",
    re.I,
)

# Audited 2027 page totals exclude the title, notes and repeated column headings.
# The smaller catalogues also have a known faculty and extended-deadline count.
_LAYOUT_2027 = {
    "Chinese": ([9, 25, 24, 15, 16, 21, 8, 14, 21, 25, 16, 10], 40, 5),
    "English": ([7, 9, 15, 13, 5, 4], 23, 14),
}
# These published IDs were hashed with a trailing fragment of the faculty URL.
_LEGACY_ENGLISH_FACULTIES = {
    "Ocean College",
    "College of Electrical Engineering",
    "International Business School, Zhejiang University (ZIBS)",
}

PdfPayloadFetcher = Callable[[str], str]


class ZJUAdapter(BaseProgrammeAdapter):
    """Discover international master's programmes from ZJU's official PDFs."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Latest published autumn international intake"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL,)
    catalogue_limitation_reason = (
        "ZJU opens applications on the guide's publication date. "
        "The catalogues supply non-scholarship closing dates."
    )

    def __init__(
        self,
        minimum_expected_chinese_programmes: int | None = None,
        minimum_expected_english_programmes: int | None = None,
        minimum_catalog_year: int = 2026,
        pdf_payload_fetcher: PdfPayloadFetcher | None = None,
    ) -> None:
        self.minimum_expected_chinese_programmes = minimum_expected_chinese_programmes
        self.minimum_expected_english_programmes = minimum_expected_english_programmes
        self.minimum_catalog_year = minimum_catalog_year
        self.pdf_payload_fetcher = pdf_payload_fetcher or _fetch_pdf_payload

    def parse_catalog_from_fetcher(self, fetcher) -> DiscoveredCatalog:
        html = fetcher(CATALOG_URL)
        year, sources = _latest_catalogues(html)
        if year == 2027:
            page = BeautifulSoup(html, "html.parser")
            text = _normalise(page.get_text())
            if (
                "Applications are open from the date of publication until February 28, 2027."
                not in text
                or "The application deadline for certain programs is May 31, 2027."
                not in text
                or "enroll in early September 2027" not in text
                or not page.find("a", href=APPLICATION_URL + "#/login")
            ):
                raise ValueError(
                    "ZJU 2027 admissions guide or application portal changed"
                )
        if year < self.minimum_catalog_year:
            raise ValueError(
                f"ZJU's latest matched master's catalogues are for {year}; expected "
                f"{self.minimum_catalog_year} or later"
            )
        programmes = []
        for language, minimum, previous_floor in (
            ("Chinese", self.minimum_expected_chinese_programmes, 220),
            ("English", self.minimum_expected_english_programmes, 55),
        ):
            rows = _catalogue_programmes(
                self.pdf_payload_fetcher(sources[language]),
                language=language,
                source_url=sources[language],
                catalog_year=year,
                check_layout=year == 2027 and minimum is None,
            )
            if minimum is None:
                minimum = (
                    sum(_LAYOUT_2027[language][0]) if year == 2027 else previous_floor
                )
            if len(rows) < minimum:
                raise ValueError(
                    f"ZJU's official {language}-taught catalogue only contained "
                    f"{len(rows)} master's programmes; expected at least {minimum}"
                )
            programmes.extend(rows)
        programmes.sort(key=lambda item: item.id)
        if len({programme.id for programme in programmes}) != len(programmes):
            raise ValueError("ZJU official catalogues generated duplicate IDs")
        self.intake = f"Autumn {year}"
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _latest_catalogues(html: str) -> tuple[int, dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    candidates: dict[int, dict[str, str]] = {}
    for link in soup.select("a[href]"):
        title = _normalise(link.get_text())
        if title.casefold() == "download":
            paragraph = link.find_parent("p")
            if paragraph is None:
                continue
            # Word-generated HTML splits individual words and the year across spans.
            title = re.sub(
                r"^\d+\.\s*|\s*\(Download\)$",
                "",
                _normalise(paragraph.get_text()),
                flags=re.I,
            )
            if len(paragraph.select("a[href]")) != 1 and "Master" in title:
                raise ValueError("ZJU master's catalogue has ambiguous downloads")
        match = _CATALOG_TITLE_RE.fullmatch(title)
        if match is None:
            continue
        source_url = urljoin(CATALOG_URL, str(link["href"]))
        if not _is_official_pdf(source_url):
            raise ValueError(f"ZJU catalogue linked a non-official PDF: {source_url}")
        pair = candidates.setdefault(int(match.group("year")), {})
        language = match.group("language").title()
        if language in pair and pair[language] != source_url:
            raise ValueError(
                "ZJU master's catalogue has multiple PDFs for one language"
            )
        pair[language] = source_url
    year = max(candidates, default=0)
    if not year or len(set(candidates[year].values())) != 2:
        raise ValueError("ZJU admissions guide lacks matched master's catalogues")
    return year, candidates[year]


def _catalogue_programmes(
    value: str,
    *,
    language: str,
    source_url: str,
    catalog_year: int,
    check_layout: bool = False,
) -> list[DiscoveredProgramme]:
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("ZJU master's catalogue payload is invalid") from exc
    pages = payload.get("pages") if isinstance(payload, dict) else None
    if not isinstance(pages, list):
        raise ValueError("ZJU master's catalogue payload lacked PDF pages")
    expected_title = f"{language}-taught Master's Degree Programs {catalog_year}"
    if not any(
        expected_title in _normalise(cell)
        for page in pages
        for row in page.get("rows", [])
        for cell in row
    ):
        raise ValueError(f"ZJU {language}-taught PDF had an unexpected year or title")

    if catalog_year == 2027 and not any(
        "Except for programs with specially marked application deadlines, "
        "the application deadline for all other programs is February 28, 2027 (Beijing Time)."
        in _normalise(row[0])
        for row in pages[0]["rows"]
        if row
    ):
        raise ValueError("ZJU 2027 catalogue deadline policy changed")

    # A PDF can change in place. Preserve null (merged) versus empty cells
    # while ignoring line wrapping and whitespace differences.
    tables = [
        [
            [None if cell is None else _normalise(cell) for cell in row]
            for row in page.get("rows", [])
        ]
        for page in pages
    ]
    document_hash = hashlib.sha256(
        json.dumps(tables, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    page_counts = []
    programmes = []
    seen = set()
    for page_number, table in enumerate(tables, 1):
        school = ""
        notes = None
        before = len(programmes)
        for row_number, row in enumerate(table, 1):
            cells = [cell or "" for cell in row]
            if len(cells) < 5 or not cells[1] or not _DURATION_RE.search(cells[2]):
                continue
            if cells[0]:
                school = _faculty_name(cells[0])
            if not school:
                raise ValueError("ZJU catalogue programme row lacked a school")
            name = cells[1]
            # pdfplumber uses None for a vertically merged cell. A genuine
            # empty cell ("") ends the previous exception, even within a school.
            if row[4] is not None:
                notes = cells[4]
            windows, evidence = _deadlines(catalog_year, notes, source_url)
            identity = school
            if language == "English" and school in _LEGACY_ENGLISH_FACULTIES:
                identity += " main.htm"
            canonical = f"{language}|{identity}|{name}"
            if canonical in seen:
                continue
            existing_cs = (
                language == "English" and name == "Computer Science and Technology"
            )
            digest = hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:12]
            programme_id = (
                EXISTING_CS_ID
                if existing_cs
                else f"zju-{language.lower()}-master-{digest}"
            )
            programmes.append(
                DiscoveredProgramme(
                    id=programme_id,
                    name=f"{name} ({language}-taught)",
                    degree_type=(
                        "Professional Master" if "(Professional)" in name else "Master"
                    ),
                    faculty=school,
                    department=name,
                    source_url=source_url,
                    application_url=APPLICATION_URL,
                    windows=windows,
                    deadline_text=f"PDF page {page_number}, row {row_number}. {evidence}",
                    parse_status="incomplete" if windows else "no-deadline",
                    retrieval_method="official-international-master-catalogue-pdf-table",
                    evidence_quality="official-full-text",
                    evidence_document_hash=document_hash,
                )
            )
            seen.add(canonical)
        page_counts.append(len(programmes) - before)
    if check_layout:
        counts, faculties, extended = _LAYOUT_2027[language]
        if (
            page_counts != counts
            or len({p.faculty for p in programmes}) != faculties
            or sum(p.windows[0].closes_at == "2027-05-31" for p in programmes)
            != extended
        ):
            raise ValueError(
                f"ZJU {language} 2027 catalogue changed; review its rows, faculties or deadlines"
            )
    return programmes


def _eligibility(notes: str) -> tuple[list[str], str]:
    # Only map complete, verified clauses. Keep unfamiliar or combined
    # restrictions out of the general queue without exposing contact details.
    matches = []
    for clause, category in _ELIGIBILITY.items():
        condition = re.search(
            rf"(?:^|[.,])\s*{re.escape(clause)}\.?(?=$|\s+\d+\.)", notes
        )
        if condition:
            matches.append((clause, category))
            notes = notes[: condition.start()] + " " + notes[condition.end() :]
    unknown = _RESTRICTION_RE.findall(notes)
    if unknown or len(matches) > 1:
        cues = [clause for clause, _ in matches] + unknown
        return [], "Review eligibility before approval. " + ", ".join(cues)
    if matches:
        clause, category = matches[0]
        return [category], clause
    return ["international-students"], ""


def _deadlines(
    year: int, notes: str | None, source: str
) -> tuple[list[DiscoveredWindow], str]:
    if year != 2027:
        return [], (
            f"ZJU's {year} catalogue requires a separate deadline review. "
            "No date is carried forward to a later intake."
        )
    if notes is None:
        raise ValueError("ZJU 2027 programme has an unresolved merged notes cell")
    closes_at = "2027-02-28"
    if re.search(r"deadline", notes, re.I):
        if (
            not re.search(
                r"Application Deadline\s*[:：]\s*May 31st,\s*2027\b", notes, re.I
            )
            or notes.lower().count("deadline") != 1
        ):
            raise ValueError("Unrecognised ZJU programme deadline")
        closes_at = "2027-05-31"
    categories, restriction = _eligibility(notes)
    round_name = "International master's application (excluding scholarships)"
    if restriction:
        round_name += " — restricted eligibility"
    return [
        DiscoveredWindow(
            round=round_name,
            applicant_categories=categories,
            intake="Autumn 2027",
            opens_at_basis="missing",
            closes_at=closes_at,
            source_url=source,
        )
    ], (
        f"ZJU's 2027 master's catalogue gives a non-scholarship deadline of {closes_at}. "
        f"Applications open on the guide's publication date. {restriction}"
    ).rstrip()


def _fetch_pdf_payload(url: str) -> str:
    if not _is_official_pdf(url):
        raise ValueError(f"Refusing to fetch a non-official ZJU PDF: {url}")
    request = Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
    with urlopen(request, timeout=45) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("ZJU master's catalogue PDF exceeded the download limit")
    pages = []
    with pdfplumber.open(BytesIO(raw)) as pdf:
        for page in pdf.pages:
            rows = [row for table in page.extract_tables() for row in table]
            pages.append({"rows": rows})
    return json.dumps({"pages": pages}, ensure_ascii=False)


def _faculty_name(value: str) -> str:
    without_urls = re.sub(r"https?://\S+", " ", value, flags=re.IGNORECASE)
    without_url_fragments = re.sub(
        r"\S*(?:\.cn|\.edu|/)[^\s]*",
        " ",
        without_urls,
        flags=re.IGNORECASE,
    )
    return _normalise(without_url_fragments).removesuffix(" main.htm")


def _is_official_pdf(value: str) -> bool:
    parsed = urlparse(value)
    return (
        parsed.scheme == "https"
        and parsed.hostname == "iczu.zju.edu.cn"
        and parsed.path.lower().endswith(".pdf")
    )


def _normalise(value: object) -> str:
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _slug(value: object) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", _normalise(value))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
