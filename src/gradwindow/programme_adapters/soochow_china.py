from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from datetime import date
from io import BytesIO
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher

CATALOG_PAGE_URL = "https://yjs.suda.edu.cn/ea/63/c8386a715363/page.htm"
GUIDE_URL = "https://yjs.suda.edu.cn/ea/64/c8386a715364/page.htm"
APPLICATION_URL = "https://yz.chsi.com.cn/"
_TITLE = "苏州大学2027年硕士研究生招生专业目录"
_PROGRAMME_RE = re.compile(
    r"^(\d{4}[0-9A-Z]{2})(.+?)（([^（）]*(?:学术学位|专业学位)[^（）]*)）"
)
_PERIOD = re.compile(
    r"(预报名|报名)时间为(20\d{2})年(\d{1,2})月(\d{1,2})日至(\d{1,2})月(\d{1,2})日"
)
# Unique faculty/major pairs independently checked against the public seat plan
# https://yjs.suda.edu.cn/ea/62/c8386a715362/page.htm . No faculty 027 this year.
_COUNTS = {
    "001": 6,
    "002": 4,
    "003": 3,
    "004": 4,
    "005": 2,
    "006": 3,
    "007": 3,
    "008": 4,
    "009": 7,
    "010": 11,
    "011": 4,
    "012": 2,
    "013": 3,
    "014": 5,
    "015": 5,
    "016": 6,
    "017": 5,
    "018": 7,
    "019": 7,
    "020": 3,
    "021": 2,
    "022": 4,
    "023": 18,
    "024": 3,
    "025": 37,
    "026": 3,
    "028": 2,
    "029": 3,
    "030": 2,
    "031": 1,
    "032": 6,
    "033": 2,
    "034": 2,
    "035": 1,
}
Rows = list[tuple[str, str, str]]


class SoochowChinaAdapter:
    university_id = "soochow-university-china"
    catalog_url = CATALOG_PAGE_URL
    guide_url = GUIDE_URL
    application_url = APPLICATION_URL
    intake = "Autumn 2027"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_PAGE_URL, GUIDE_URL)
    known_programme_window_scope_type = "institution"
    known_programme_window_scope_id = "soochow-university-china"

    def __init__(
        self,
        minimum_expected_programmes: int = 180,
        maximum_expected_programmes: int = 180,
        catalogue_fetcher: Callable[[str], Rows] | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.catalogue_fetcher = catalogue_fetcher or _fetch_catalogue

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        group = _deadline_group(fetcher(GUIDE_URL))
        url = _catalogue_pdf_url(fetcher(CATALOG_PAGE_URL))
        programmes = _programmes(self.catalogue_fetcher(url), url)
        if (
            not self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(f"Soochow programme count needs review: {len(programmes)}")
        return DiscoveredCatalog(
            application_opens_at=group.windows[0].opens_at,
            programmes=[*programmes, group],
        )


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _catalogue_pdf_url(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    nodes = soup.select(".wp_pdf_player[pdfsrc]")
    if not soup.title or _compact(soup.title.get_text()) != _TITLE or len(nodes) != 1:
        raise ValueError("Soochow must link one current catalogue")
    url = urljoin(CATALOG_PAGE_URL, str(nodes[0]["pdfsrc"]))
    if not re.fullmatch(
        r"https://yjs\.suda\.edu\.cn/_upload/article/files/[\w/-]+\.pdf", url
    ):
        raise ValueError("Soochow catalogue PDF is not an official HTTPS source")
    return url


def _index(text: str) -> dict[int, tuple[str, str]]:
    title, *lines = text.strip().splitlines()
    if _compact(title) != _TITLE:
        raise ValueError("Soochow PDF year or title changed")
    index = {}
    for line in lines:
        match = re.fullmatch(r"(\d{3})(.+?)\.{3,}(\d+)", _compact(line))
        if not match or int(match[3]) <= max(index, default=0):
            raise ValueError("Soochow faculty index needs review")
        index[int(match[3])] = (match[1], match[2])
    return index


def _table_cells(table: list[list[str | None]]) -> list[str]:
    if not table or _compact(table[0][0] or "") != "专业代码、名称及研究方向":
        return []
    return [row[0] or "" for row in table[1:]]


def _fetch_catalogue(url: str) -> Rows:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=40,
        max_bytes=1_000_000,
        accept="application/pdf,*/*;q=0.8",
        extra_headers={"Referer": CATALOG_PAGE_URL},
    )
    if (
        page.truncated
        or not page.raw_bytes.startswith(b"%PDF")
        or not page.final_url.startswith("https://yjs.suda.edu.cn/")
    ):
        raise ValueError("Soochow catalogue did not return a bounded official PDF")
    with pdfplumber.open(BytesIO(page.raw_bytes)) as pdf:
        if len(pdf.pages) != 73:
            raise ValueError("Soochow 2027 catalogue page count changed")
        index = _index("\n".join(p.extract_text() for p in pdf.pages[:2]))
        if 1 not in index or [v[0] for v in index.values()] != list(_COUNTS):
            raise ValueError("Soochow faculty list changed")
        rows = []
        for number, p in enumerate(pdf.pages[2:], 1):
            if number in index:
                code, faculty = index[number]
                if not _compact(p.extract_text()).startswith(code + faculty):
                    raise ValueError(f"Soochow index mismatch at page {number}")
            for table in p.extract_tables():
                rows.extend((code, faculty, cell) for cell in _table_cells(table))
            p.close()
    counts = Counter(unit for unit, _, _ in rows)
    # The two separate MBA direction rows share a single admissions code.
    if counts != Counter(_COUNTS) + Counter({"002": 1}):
        raise ValueError("Soochow department coverage changed")
    return rows


def _programmes(rows: Rows, source_url: str) -> list[DiscoveredProgramme]:
    programmes = {}
    mba_tracks = set()
    for faculty_code, faculty, cell in rows:
        text = _compact(cell)
        match = _PROGRAMME_RE.match(text)
        if not match or "全日制" not in text:
            raise ValueError(f"Soochow unreadable programme under {faculty_code}")
        code, name, label = match.groups()
        programme_id = f"soochow-{faculty_code}-{code.lower()}"
        if programme_id == "soochow-002-125100":
            track = re.match(r"(01|02)（非全日制）(?:科创)?MBA", text[match.end() :])
            if (
                not track
                or track[1] in mba_tracks
                or name != "工商管理"
                or label != "专业学位"
            ):
                raise ValueError("Soochow MBA tracks changed")
            mba_tracks.add(track[1])
        elif programme_id in programmes:
            raise ValueError(f"Soochow duplicate programme {programme_id}")
        programmes[programme_id] = DiscoveredProgramme(
            id=programme_id,
            name=name,
            degree_type=label,
            faculty=faculty,
            department=faculty,
            source_url=source_url,
            application_url=APPLICATION_URL,
            windows=[],
            deadline_text="Soochow's 2027 master's catalogue. National exam registration is tracked once for domestic applicants.",
            parse_status="no-deadline",
            retrieval_method="official-2027-masters-catalogue-pdf",
            evidence_quality="official-full-text",
        )
    if mba_tracks and len(mba_tracks) != 2:
        raise ValueError("Soochow MBA tracks incomplete")
    return sorted(programmes.values(), key=lambda p: p.id)


def _deadline_group(html: str) -> DiscoveredProgramme:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one(".wp_articlecontent")
    text = _compact(body.get_text()) if body else ""
    periods = _PERIOD.findall(text)
    if (
        not soup.title
        or _compact(soup.title.get_text()) != "苏州大学2027年硕士研究生招生简章"
        or "https://yz.chsi.com.cn）参加报名" not in text
        or [p[0] for p in periods] != ["报名", "预报名"]
    ):
        raise ValueError("Soochow 2027 guide, portal or registration rounds changed")
    windows = []
    for label, y, m, d, end_m, end_d in reversed(periods):
        opens = date(int(y), int(m), int(d)).isoformat()
        closes = date(int(y), int(end_m), int(end_d)).isoformat()
        if (
            y != "2026"
            or opens > closes
            or (windows and windows[-1].closes_at >= opens)
        ):
            raise ValueError("Soochow registration date conflict")
        windows.append(
            DiscoveredWindow(
                round="National master's pre-registration"
                if label == "预报名"
                else "National master's formal registration",
                applicant_categories=["domestic-students"],
                opens_at=opens,
                closes_at=closes,
                intake=SoochowChinaAdapter.intake,
                source_url=GUIDE_URL,
                opens_at_basis="official",
            )
        )
    return DiscoveredProgramme(
        id="soochow-national-master-admissions",
        name="National master's admissions",
        degree_type="Master",
        faculty="Graduate School",
        department="Graduate Admissions Office",
        source_url=GUIDE_URL,
        application_url=APPLICATION_URL,
        windows=windows,
        deadline_text="Soochow's 2027 master's guide lists national exam pre-registration and formal registration for domestic applicants.",
        parse_status="parsed",
        retrieval_method="official-2027-masters-guide-html",
        evidence_quality="official-full-text",
    )
