from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from io import BytesIO
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise

CATALOG_URL = "https://yz.scut.edu.cn/sszs/list.htm"
APPLICATION_URL = "https://yz.chsi.com.cn/"

_PLAN = re.compile(
    r"关于公示华南理工大学(20\d{2})年接收推荐免试.*及公布统考可用计划的通知"
)
_REGISTRATION = re.compile(r"华南理工大学(20\d{2})年全国硕士研究生招生考试网报公告")
_ARTICLE_URL = re.compile(r"https://yz\.scut\.edu\.cn/\d{4}/\d{4}/c\d+a\d+/page\.htm")
_PDF_URL = re.compile(r"https://yz\.scut\.edu\.cn/_upload/article/files/[\w/-]+\.pdf")
_PERIOD = re.compile(
    r"(预报名|正式报名)时间[：:](20\d{2})年(\d{1,2})月(\d{1,2})日至"
    r"(\d{1,2})月(\d{1,2})日"
)
_HEADER = ["招生学院（系）名称", "招生专业代码及名称", "学习方式", "统考可用计划"]
Rows = list[list[str | None]]


class SCUTAdapter:
    university_id = "south-china-university-of-technology"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "National master's admission"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (CATALOG_URL,)
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "scut-national-master-admissions"
    catalogue_limitation_reason = (
        "The published seat plan covers national exam applicants only. "
        "Recommendation, separate examination and international routes are excluded."
    )

    def __init__(
        self,
        minimum_expected_programmes: int = 95,
        maximum_expected_programmes: int = 105,
        plan_fetcher: Callable[[str, int], Rows] | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.plan_fetcher = plan_fetcher or _fetch_plan

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        year, notice, registration = _notices(fetcher(CATALOG_URL))
        pdf = _attachment(fetcher(notice), year)
        group = _admission_group(fetcher(registration), registration, year)
        programmes = _programmes(self.plan_fetcher(pdf, year), pdf, year)
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"SCUT plan contained {len(programmes)} master's programmes; "
                f"expected {self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        return DiscoveredCatalog(
            application_opens_at=group.windows[0].opens_at,
            programmes=[*programmes, group],
        )


def _notices(html: str) -> tuple[int, str, str]:
    years: dict[int, dict[str, set[str]]] = {}
    for link in BeautifulSoup(html, "html.parser").select("a[href]"):
        label = normalise(link.get_text(" ", strip=True))
        url = urljoin(CATALOG_URL, str(link["href"]))
        if url.startswith("javascript:"):
            continue
        for kind, pattern in (("plan", _PLAN), ("registration", _REGISTRATION)):
            match = pattern.fullmatch(label)
            if match:
                if not _ARTICLE_URL.fullmatch(url):
                    raise ValueError("SCUT notice is not an official article")
                pair = years.setdefault(int(match[1]), {})
                pair.setdefault(kind, set()).add(url)
    year = max(years, default=0)
    pair = years.get(year, {})
    if any(len(pair.get(kind, ())) != 1 for kind in ("plan", "registration")):
        raise ValueError("SCUT needs a matching plan and registration notice")
    return year, pair["plan"].pop(), pair["registration"].pop()


def _attachment(html: str, year: int) -> str:
    # The other attachments list named students admitted by recommendation.
    links = {
        urljoin(CATALOG_URL, str(link["href"]))
        for link in BeautifulSoup(html, "html.parser").select(
            ".wp_articlecontent a[href]"
        )
        if normalise(link.get_text(" ", strip=True))
        == f"{year}年硕士研究生招生统考可用计划公示"
    }
    if len(links) != 1 or not _PDF_URL.fullmatch(url := links.pop()):
        raise ValueError("SCUT notice needs one official master's seat plan")
    return url


def _fetch_plan(url: str, year: int) -> Rows:
    response = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=60,
        max_bytes=2_000_000,
        accept="application/pdf",
    )
    if response.truncated or not response.raw_bytes.startswith(b"%PDF"):
        raise ValueError("SCUT did not return a bounded PDF")
    rows: Rows = []
    counts = []
    with pdfplumber.open(BytesIO(response.raw_bytes)) as pdf:
        for page in pdf.pages:
            # In the 2027 PDF the year is a separate text object below the title.
            lines = page.extract_text().splitlines()[:2]
            title = "".join(lines)
            tables = page.extract_tables()
            if (
                not title.startswith(
                    (
                        f"年硕士研究生招生统考可用计划{year}",
                        f"{year}年硕士研究生招生统考可用计划",
                    )
                )
                or len(tables) != 1
                or not tables[0]
                or tables[0][0] != _HEADER
                or not tables[0][1:]
                or not tables[0][1][0]
            ):
                raise ValueError("SCUT plan year, title or table layout changed")
            counts.append(len(tables[0]) - 1)
            rows.extend(tables[0][1:])
    if year == 2027:
        faculties = {r[0] for r in rows if r and r[0]}
        codes = {r[1][:6] for r in rows if len(r) == 4 and r[1]}
        if counts != [47, 49, 44] or len(faculties) != 38 or len(codes) != 103:
            raise ValueError("SCUT 2027 seat plan, faculty or code totals changed")
    return rows


def _programmes(rows: Rows, url: str, year: int) -> list[DiscoveredProgramme]:
    faculty = ""
    names: dict[str, str] = {}
    routes: dict[str, list[tuple[str, str]]] = {}
    seen = set()
    for row in rows:
        if len(row) != 4:
            raise ValueError("SCUT plan has an incomplete row")
        unit, label, mode, seats = [normalise(cell or "") for cell in row]
        faculty = unit or faculty
        major = re.fullmatch(r"(\d{4}[A-Z0-9]\d)([\u4e00-\u9fff（）]+)", label)
        quota = re.fullmatch(r"(\d+)(?:（含单考计划(\d+)）)?", seats)
        if not faculty or not major or not quota or mode not in {"全日制", "非全日制"}:
            raise ValueError("SCUT plan has an invalid programme or seat count")
        code, name = major.groups()
        key = (faculty, code, mode)
        if name != names.setdefault(code, name) or key in seen:
            raise ValueError("SCUT plan has conflicting names or duplicate routes")
        seen.add(key)
        available = int(quota[1]) - int(quota[2] or 0)
        if available < 0:
            raise ValueError("SCUT separate examination seats exceed the total")
        if available:
            routes.setdefault(code, []).append((faculty, mode))

    programmes = []
    for code, entries in routes.items():
        units = "、".join(dict.fromkeys(unit for unit, _ in entries))
        detail = "；".join(f"{unit}（{mode}）" for unit, mode in entries)
        programmes.append(
            DiscoveredProgramme(
                id=f"scut-{code.lower()}",
                name=names[code],
                degree_type="Master",
                faculty=units,
                department="",
                source_url=url,
                application_url=APPLICATION_URL,
                windows=[],
                deadline_text=(
                    f"SCUT {year} national exam seat plan for {code}: {detail}. "
                    "Separate examination seats are excluded."
                ),
                parse_status="no-deadline",
                retrieval_method="official-national-master-seat-plan-pdf",
                evidence_quality="official-full-text",
            )
        )
    return programmes


def _admission_group(html: str, url: str, year: int) -> DiscoveredProgramme:
    page = BeautifulSoup(html, "html.parser")
    title = (
        _REGISTRATION.fullmatch(page.title.get_text(strip=True)) if page.title else None
    )
    body = page.select_one(".wp_articlecontent")
    text = re.sub(r"\s+", "", body.get_text()) if body else ""
    periods = _PERIOD.findall(text)
    if (
        not title
        or int(title[1]) != year
        or APPLICATION_URL not in text
        or [p[0] for p in periods] != ["预报名", "正式报名"]
    ):
        raise ValueError("SCUT registration year, portal or dates changed")
    windows = []
    for label, y, month, day, end_month, end_day in periods:
        opens = date(int(y), int(month), int(day)).isoformat()
        closes = date(int(y), int(end_month), int(end_day)).isoformat()
        if (
            int(y) != year - 1
            or opens > closes
            or (windows and opens <= windows[-1].closes_at)
        ):
            raise ValueError("SCUT registration periods overlap or have the wrong year")
        windows.append(
            DiscoveredWindow(
                round=(
                    "National master's pre-registration"
                    if label == "预报名"
                    else "National master's formal registration"
                ),
                applicant_categories=["domestic-students"],
                opens_at=opens,
                closes_at=closes,
                intake=f"Autumn {year}",
                source_url=url,
                opens_at_basis="official",
            )
        )
    return DiscoveredProgramme(
        id=SCUTAdapter.known_programme_window_scope_id,
        name="National master's admissions",
        degree_type="Master",
        faculty="Graduate School",
        department="Graduate Admissions Office",
        source_url=url,
        application_url=APPLICATION_URL,
        windows=windows,
        deadline_text=(
            f"SCUT's {year} national master's examination notice specifies "
            "pre-registration and formal registration on the national portal."
        ),
        parse_status="parsed",
        retrieval_method="official-national-master-registration-html",
        evidence_quality="official-full-text",
    )
